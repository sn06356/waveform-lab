"""课程化实验平台后端服务测试（课程加载、勾选门槛、Atlas 真实仪器测量与报告）。"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

from backend.apis.waveform.ai_service import AIService
from backend.apis.waveform.course_loader import CourseRepository, builtin_course_dir
from backend.apis.waveform.experiment_service import ExperimentError, ExperimentService
from backend.apis.waveform.operation_engine import OperationExecutor


QUIZ_OK = [1, 1, 1, 1, 1]
VALID_REPORT = """# 波形发生电路设计实验报告

## 一、实验目的
掌握 RC 桥式正弦波振荡电路和方波、三角波发生器的组成与工作原理。

## 二、实验原理
振荡频率 f0 = 1 / (2πRC)，C = 0.01µF，10K 对应 1591.55Hz，20K 对应 795.77Hz，100K 对应 159.15Hz。
正反馈系数 Fu = Uf / Uo = 0.70 / 2.10 ≈ 0.3333。
方波、三角波频率 1000Hz，方波 Vpp = 12V，三角波 Vpp = 6V，上升时间 1.0µs，下降时间 1.0µs。

## 三、实验数据
实测数据见上表，测量值与理论值的偏差均小于 10%。

## 四、结论
综上所述，实验测得各参数与理论值基本一致，误差较小，验证了 RC 桥式振荡电路和方波三角波发生器的原理。
"""


class FakeAtlas:
    """只实现 ExperimentService 会用到的 AtlasClient 接口。"""

    def __init__(self) -> None:
        self.scope_present = True
        self.frequency = 1591.55
        self.vpp1 = 6.0
        self.vpp2 = 6.0
        self.rise_s = 1e-6
        self.fall_s = 1e-6
        self.uo = 2.10
        self.uf = 0.70
        self.commands: List[str] = []
        self.sessions_requested = 0
        self.sessions_released = 0
        self.actions: List[Dict[str, Any]] = []

    def find_instrument(self, instrument_type: str) -> Optional[Dict[str, Any]]:
        if instrument_type == 'OSCILLOSCOPE' and self.scope_present:
            return {
                'key': 'SCOPE1',
                'label': 'Fake Scope',
                'instrumentType': 'OSCILLOSCOPE',
                'connection': 'AVAILABLE',
                'supportsSCPI': True,
            }
        if instrument_type == 'DC_POWER_SUPPLY':
            return {
                'key': 'PSU1',
                'label': 'Fake PSU',
                'instrumentType': 'DC_POWER_SUPPLY',
                'connection': 'AVAILABLE',
                'supportsSCPI': True,
            }
        return None

    def find_instruments(self, instrument_type: str) -> List[Dict[str, Any]]:
        if instrument_type == 'OSCILLOSCOPE':
            instrument = self.find_instrument(instrument_type)
            return [instrument] if instrument else []
        if instrument_type == 'DC_POWER_SUPPLY':
            instrument = self.find_instrument(instrument_type)
            return [instrument] if instrument else []
        if instrument_type == 'DIGITAL_MULTIMETER':
            return [
                {
                    'key': 'DMM1',
                    'label': 'Fake DMM Uo',
                    'instrumentType': 'DIGITAL_MULTIMETER',
                    'connection': 'AVAILABLE',
                    'supportsSCPI': True,
                },
                {
                    'key': 'DMM2',
                    'label': 'Fake DMM Uf',
                    'instrumentType': 'DIGITAL_MULTIMETER',
                    'connection': 'AVAILABLE',
                    'supportsSCPI': True,
                },
            ]
        return []

    def require_available(self, instrument: Dict[str, Any]) -> None:
        return None

    def request_session(self, device_key: str) -> None:
        self.sessions_requested += 1

    def release_session(self, device_key: str) -> None:
        self.sessions_released += 1

    def _value_for(self, device_key: str, command: str) -> Any:
        if 'FREQuency?' in command:
            return self.frequency
        if 'VPP?' in command:
            return self.vpp1 if 'CHAN1' in command else self.vpp2
        if 'RISetime?' in command:
            return self.rise_s
        if 'FALLtime?' in command:
            return self.fall_s
        if 'VOLTage:AC?' in command or 'VOLTage:DC?' in command:
            if '(@1)' in command:
                return self.uo
            if '(@2)' in command:
                return self.uf
            if device_key == 'DMM1':
                return self.uo
            return self.uf
        if ':WAVeform:DATA?' in command:
            return '0,1,0,-1'
        if ':WAVeform:XINCrement?' in command:
            return '0.001'
        if ':WAVeform:XORigin?' in command:
            return '0'
        return ''

    def scpi_execute(self, device_key: str, command: str, timeout_ms: int = 5000) -> Dict[str, Any]:
        self.commands.append(command)
        return {'success': True, 'response': self._value_for(device_key, command), 'error': '', 'command': command}

    def must_scpi(self, device_key: str, command: str, timeout_ms: int = 5000) -> Any:
        result = self.scpi_execute(device_key, command, timeout_ms)
        return result['response']

    def scpi_batch(self, device_key: str, commands: List[str], timeout_ms: int = 5000) -> Dict[str, Any]:
        responses = []
        for command in commands:
            result = self.scpi_execute(device_key, command, timeout_ms)
            responses.append(result['response'])
        return {'success': True, 'responses': responses, 'error': ''}

    def call_action(self, action_name: str, timeout: float = 15.0, **kwargs: Any) -> Any:
        self.actions.append({'action': action_name, 'timeout': timeout, 'kwargs': kwargs})
        return {'success': True, 'action': action_name, 'kwargs': kwargs}


class FakeMissingScopeAtlas(FakeAtlas):
    def find_instrument(self, instrument_type: str) -> Optional[Dict[str, Any]]:
        if instrument_type == 'OSCILLOSCOPE':
            return None
        return super().find_instrument(instrument_type)

    def find_instruments(self, instrument_type: str) -> List[Dict[str, Any]]:
        if instrument_type == 'OSCILLOSCOPE':
            return []
        return super().find_instruments(instrument_type)


class FakeSingleDmmAtlas(FakeAtlas):
    def find_instruments(self, instrument_type: str) -> List[Dict[str, Any]]:
        instruments = super().find_instruments(instrument_type)
        if instrument_type == 'DIGITAL_MULTIMETER':
            return instruments[:1]
        return instruments


def _new_service(engine, atlas=None, repository=None) -> ExperimentService:
    return ExperimentService(engine=engine, atlas=atlas, sync_attributes=False, repository=repository)


def _state(service: ExperimentService) -> Dict[str, Any]:
    return service.get_state()['state']


def _step(service: ExperimentService, step_id: str) -> Dict[str, Any]:
    payload = service.get_state()
    return next(step for step in payload['steps'] if step['id'] == step_id)


def _store(service: ExperimentService, step_id: str, option: Optional[str] = None) -> Dict[str, Any]:
    state = _state(service)
    if option is not None:
        return ((state.get('option_checks') or {}).get(step_id) or {}).get(option) or {}
    return (state.get('checks') or {}).get(step_id) or {}


def _complete_checklist(service: ExperimentService, step_id: str) -> None:
    step = _step(service, step_id)
    for item in step.get('items', []):
        if item.get('required', True) and not _store(service, step_id).get(item['id']):
            service.confirm_checklist(step_id, item['id'], True)
    result = service.complete_checklist(step_id)
    assert result['result'].get('next_step') == _state(service)['current_step']


def _confirm_required_checks(service: ExperimentService, step_id: str, option: Optional[str] = None) -> None:
    step = _step(service, step_id)
    measurement = step.get('measurement') or {}
    replace_cfg = measurement.get('replace_component') or {}
    for item in measurement.get('manual_checks', []):
        if not item.get('required', True):
            continue
        if _store(service, step_id, option).get(item['id']):
            continue
        if item['id'] == replace_cfg.get('check_item'):
            # 更换器件类确认项必须先断电再勾选。
            if _state(service)['power_on']:
                service.power_supply_control(False)
            service.confirm_checklist(step_id, item['id'], True, option)
            if measurement.get('power_required'):
                service.power_supply_control(True)
        else:
            service.confirm_checklist(step_id, item['id'], True, option)


def _read_and_submit(service: ExperimentService, step_id: str, option: Optional[str] = None):
    _confirm_required_checks(service, step_id, option)
    payload = service.read_measurement(step_id, option)
    reading = payload['result']['reading']
    result = service.submit_measurement(step_id, reading['values'], option)
    assert result['result']['passed'] is True, result
    return reading


def _to_rc_sweep(service: ExperimentService) -> None:
    service.reset_experiment()
    service.start_experiment()
    service.mark_microcourse_watched(True)
    quiz = service.submit_quiz(QUIZ_OK)
    assert quiz['result']['passed'] is True
    _complete_checklist(service, 'prepare')
    _complete_checklist(service, 'rc_wire')
    assert _state(service)['current_step'] == 'rc_sweep'


def test_quiz_requires_microcourse_and_moves_to_prepare(engine) -> None:
    service = _new_service(engine)
    service.reset_experiment()
    service.start_experiment()
    with pytest.raises(ExperimentError, match='微课'):
        service.submit_quiz(QUIZ_OK)

    service.mark_microcourse_watched(True)
    failed = service.submit_quiz([0, 0, 0, 0, 0])
    assert failed['result']['passed'] is False
    assert failed['result']['correct'] == 0
    assert failed['result']['explanation']
    assert _state(service)['current_step'] == 'intro'

    passed = service.submit_quiz(QUIZ_OK)
    assert passed['result']['passed'] is True
    assert passed['result']['percent'] == 100
    assert _state(service)['current_step'] == 'prepare'


def test_checklist_requires_every_box_before_next(engine) -> None:
    service = _new_service(engine)
    service.reset_experiment()
    service.start_experiment()
    service.mark_microcourse_watched(True)
    service.submit_quiz(QUIZ_OK)

    step = _step(service, 'prepare')
    items = step['items']
    assert len(items) > 1
    service.confirm_checklist('prepare', items[0]['id'], True)
    with pytest.raises(ExperimentError, match='未确认'):
        service.complete_checklist('prepare')
    assert _state(service)['current_step'] == 'prepare'

    for item in items[1:]:
        service.confirm_checklist('prepare', item['id'], True)
    # 取消任一项后仍不能继续
    service.confirm_checklist('prepare', items[0]['id'], False)
    with pytest.raises(ExperimentError, match='未确认'):
        service.complete_checklist('prepare')
    service.confirm_checklist('prepare', items[0]['id'], True)
    done = service.complete_checklist('prepare')
    assert done['state']['current_step'] == 'rc_wire'


def test_measurement_requires_manual_checks_and_power(engine) -> None:
    fake = FakeAtlas()
    service = _new_service(engine, atlas=fake)
    _to_rc_sweep(service)
    with pytest.raises(ExperimentError, match='勾选'):
        service.read_measurement('rc_sweep', '10K')
    _confirm_required_checks(service, 'rc_sweep', '10K')
    step = _step(service, 'rc_sweep')
    options = {item['value']: item for item in step['measurement']['option_set']['options']}
    fake.frequency = options['10K']['theory']['frequency_hz']
    payload = service.read_measurement('rc_sweep', '10K')
    reading = payload['result']['reading']
    assert reading['source'] == 'atlas'
    assert reading['values']['frequency_hz'] > 0
    # 提交后进入下一测量步骤前，rc_adjust 未通电不能读取
    service.submit_measurement('rc_sweep', reading['values'], '10K')
    _confirm_required_checks(service, 'rc_sweep', '20K')
    fake.frequency = options['20K']['theory']['frequency_hz']
    service.submit_measurement('rc_sweep', service.read_measurement('rc_sweep', '20K')['result']['reading']['values'], '20K')
    _confirm_required_checks(service, 'rc_sweep', '100K')
    fake.frequency = options['100K']['theory']['frequency_hz']
    service.submit_measurement('rc_sweep', service.read_measurement('rc_sweep', '100K')['result']['reading']['values'], '100K')
    assert _state(service)['current_step'] == 'rc_adjust'
    with pytest.raises(ExperimentError, match='电源'):
        service.read_measurement('rc_adjust')


def test_full_flow_with_tolerance_gate_and_report(engine) -> None:
    fake = FakeAtlas()
    service = _new_service(engine, atlas=fake)
    _to_rc_sweep(service)
    _confirm_required_checks(service, 'rc_sweep', '10K')

    step = _step(service, 'rc_sweep')
    options = {item['value']: item for item in step['measurement']['option_set']['options']}
    fake.frequency = options['10K']['theory']['frequency_hz']
    reading = service.read_measurement('rc_sweep', '10K')['result']['reading']
    bad_values = dict(reading['values'])
    bad_values['frequency_hz'] = round(reading['theory']['frequency_hz'] * 1.2, 2)
    failed = service.submit_measurement('rc_sweep', bad_values, '10K')
    assert failed['result']['passed'] is False
    assert failed['result']['diagnostics']
    assert _state(service)['current_step'] == 'rc_sweep'
    assert _state(service)['current_reading'] is None

    with pytest.raises(ExperimentError, match='读取'):
        service.submit_measurement('rc_sweep', reading['values'], '10K')

    for option in ('10K', '20K', '100K'):
        _confirm_required_checks(service, 'rc_sweep', option)
        fake.frequency = options[option]['theory']['frequency_hz']
        read = service.read_measurement('rc_sweep', option)['result']['reading']
        assert read['source'] == 'atlas'
        assert read['waveform_source'] == 'atlas'
        assert len(read['waveforms']['channels']) == 2
        result = service.submit_measurement('rc_sweep', read['values'], option)
        assert result['result']['passed'] is True
    assert _state(service)['current_step'] == 'rc_adjust'

    fake.frequency = 1591.55
    fake.vpp1 = 6.0
    service.power_supply_control(True)
    _read_and_submit(service, 'rc_adjust')
    reading = _read_and_submit(service, 'rc_feedback')
    assert reading['values']['fu'] == pytest.approx(0.3333, abs=5e-3)
    _read_and_submit(service, 'rc_freq')

    _confirm_required_checks(service, 'rc_change', '20K')
    fake.frequency = 795.77
    reading = service.read_measurement('rc_change', '20K')['result']['reading']
    assert reading['option'] == '20K'
    off_values = dict(reading['values'])
    off_values['frequency_hz'] = round(reading['theory']['frequency_hz'] * 1.5, 2)
    changed = service.submit_measurement('rc_change', off_values, '20K')
    assert changed['result']['passed'] is True
    assert _state(service)['current_step'] == 'st_wire'

    _complete_checklist(service, 'st_wire')
    fake.frequency = 1000.0
    fake.vpp1 = 12.0
    fake.vpp2 = 6.0
    _read_and_submit(service, 'st_wave')
    _read_and_submit(service, 'st_edges')
    fake.frequency = 2000.0
    fake.rise_s = 0.5e-6
    fake.fall_s = 0.5e-6
    _confirm_required_checks(service, 'st_change', '5K')
    reading = service.read_measurement('st_change', '5K')['result']['reading']
    assert reading['option'] == '5K'
    service.submit_measurement('st_change', reading['values'], '5K')
    assert _state(service)['current_step'] == 'st_tl084'

    # 更换运放：必须先断电、确认后更换，再上电
    with pytest.raises(ExperimentError, match='关闭电源'):
        service.confirm_checklist('st_tl084', 'opamp_replaced', True, '5K')
    service.power_supply_control(False)
    service.confirm_checklist('st_tl084', 'opamp_replaced', True, '5K')
    assert _state(service)['components'].get('opamp') == 'TL084'
    with pytest.raises(ExperimentError, match='电源'):
        service.read_measurement('st_tl084', '5K')
    service.power_supply_control(True)
    fake.frequency = 2000.0
    fake.rise_s = 0.8e-6
    fake.fall_s = 0.8e-6
    _confirm_required_checks(service, 'st_tl084', '5K')
    reading = service.read_measurement('st_tl084', '5K')['result']['reading']
    service.submit_measurement('st_tl084', reading['values'], '5K')
    assert _state(service)['current_step'] == 'report'

    draft = service.get_report_draft()['result']['draft']
    placeholder = service.submit_report(draft)
    assert placeholder['result']['passed'] is False
    assert placeholder['result']['grade']['status'] == 'needs_revision'
    assert placeholder['result']['grade']['missing']
    assert _state(service)['current_step'] == 'report'

    ok = service.submit_report(VALID_REPORT)
    assert ok['result']['passed'] is True
    assert ok['result']['grade']['status'] == 'pass'
    assert ok['result']['grade']['source'] in ('tron', 'fallback', 'local')
    assert _state(service)['current_step'] == 'done'
    assert len(_state(service)['records']) == 11


def test_real_mode_uses_atlas_for_all_instrument_reads(engine) -> None:
    fake = FakeAtlas()
    service = _new_service(engine, atlas=fake)
    _to_rc_sweep(service)
    step = _step(service, 'rc_sweep')
    options = {option['value']: option for option in step['measurement']['option_set']['options']}
    for option in ('10K', '20K', '100K'):
        fake.frequency = options[option]['theory']['frequency_hz']
        _confirm_required_checks(service, 'rc_sweep', option)
        read = service.read_measurement('rc_sweep', option)['result']['reading']
        assert read['source'] == 'atlas'
        assert read['waveform_source'] == 'atlas'
        assert read['values']['frequency_hz'] == pytest.approx(fake.frequency, rel=1e-6)
        result = service.submit_measurement('rc_sweep', read['values'], option)
        assert result['result']['passed'] is True
    assert _state(service)['current_step'] == 'rc_adjust'

    service.power_supply_control(True)
    assert ':SOURce1:VOLTage:LEVel 12.000' in fake.commands
    assert ':SOURce2:VOLTage:LEVel -12.000' in fake.commands
    assert ':OUTPut:STATe ON' in fake.commands

    fake.frequency = 1591.55
    fake.vpp1 = 6.0
    _read_and_submit(service, 'rc_adjust')

    _confirm_required_checks(service, 'rc_feedback')
    reading = service.read_measurement('rc_feedback')['result']['reading']
    assert reading['source'] == 'atlas'
    assert reading['values']['uo_v'] == pytest.approx(2.10)
    assert reading['values']['uf_v'] == pytest.approx(0.70)
    assert reading['values']['fu'] == pytest.approx(0.3333, abs=1e-4)
    assert 'AC' in reading['note']
    service.submit_measurement('rc_feedback', reading['values'])

    fake.frequency = 1591.55
    _read_and_submit(service, 'rc_freq')
    fake.frequency = 795.77
    _read_and_submit(service, 'rc_change', '20K')
    _complete_checklist(service, 'st_wire')

    fake.frequency = 1000.0
    fake.vpp1 = 12.0
    fake.vpp2 = 6.0
    fake.rise_s = 1e-6
    fake.fall_s = 1e-6
    _read_and_submit(service, 'st_wave')
    _read_and_submit(service, 'st_edges')

    fake.frequency = 2000.0
    fake.rise_s = 0.5e-6
    fake.fall_s = 0.5e-6
    _read_and_submit(service, 'st_change', '5K')

    service.power_supply_control(False)
    assert ':OUTPut:STATe OFF' in fake.commands
    service.confirm_checklist('st_tl084', 'opamp_replaced', True, '5K')
    service.power_supply_control(True)
    fake.frequency = 2000.0
    fake.rise_s = 0.8e-6
    fake.fall_s = 0.8e-6
    _confirm_required_checks(service, 'st_tl084', '5K')
    reading = service.read_measurement('st_tl084', '5K')['result']['reading']
    assert reading['values']['rise_time_us'] == pytest.approx(0.8, abs=1e-6)
    assert reading['values']['fall_time_us'] == pytest.approx(0.8, abs=1e-6)
    service.submit_measurement('st_tl084', reading['values'], '5K')
    assert _state(service)['current_step'] == 'report'
    assert fake.sessions_requested == fake.sessions_released
    assert fake.sessions_requested > 0


def test_real_mode_without_scope_reports_error_instead_of_faking(engine) -> None:
    service = _new_service(engine, atlas=FakeMissingScopeAtlas())
    _to_rc_sweep(service)
    _confirm_required_checks(service, 'rc_sweep', '10K')
    with pytest.raises(ExperimentError, match='未找到'):
        service.read_measurement('rc_sweep', '10K')
    assert _state(service)['current_reading'] is None


def test_real_single_meter_uses_channel_commands() -> None:
    course = CourseRepository().get('waveform-oscillator')
    step = next(item for item in course['steps'] if item['id'] == 'rc_feedback')
    fake = FakeSingleDmmAtlas()
    executor = OperationExecutor(fake, course, {})
    try:
        acquired = executor.acquire(step['measurement'])
    finally:
        executor.close()
    assert acquired['raw_values']['uo_v'] == pytest.approx(2.10)
    assert acquired['raw_values']['uf_v'] == pytest.approx(0.70)
    assert any('(@1)' in command for command in fake.commands)
    assert any('(@2)' in command for command in fake.commands)
    assert fake.sessions_requested == fake.sessions_released == 1


def test_run_course_action_dispatches_power_actions(engine) -> None:
    fake = FakeAtlas()
    service = _new_service(engine, atlas=fake)
    service.reset_experiment()
    service.start_experiment()
    off = service.run_course_action('power_off')
    assert off['state']['power_on'] is False
    assert ':OUTPut:STATe OFF' in fake.commands
    on = service.run_course_action('power_on')
    assert on['state']['power_on'] is True
    assert on['state']['power_voltage'] == pytest.approx(12.0)
    assert ':SOURce1:VOLTage:LEVel 12.000' in fake.commands
    assert ':SOURce2:VOLTage:LEVel -12.000' in fake.commands
    with pytest.raises(ExperimentError, match='未定义操作'):
        service.run_course_action('does_not_exist')


def test_operation_engine_runs_declared_operations() -> None:
    course = {
        'instruments': {
            'scope': {
                'label': '示波器',
                'instrument_type': 'OSCILLOSCOPE',
                'index': 0,
                'required': True,
                'session': True,
            }
        }
    }
    fake = FakeAtlas()
    executor = OperationExecutor(fake, course, {'theory': {'frequency_hz': 1000.0}})
    try:
        executor.execute_operations(
            [
                {'op': 'transform', 'expression': '1 / (frequency_hz * 5)', 'save': 'timebase_s'},
                {
                    'op': 'scpi.write',
                    'target': 'scope',
                    'commands': [':TIMebase:MAIN:SCALe {timebase_s:.9g}'],
                    'required': True,
                },
                {
                    'op': 'scpi.batch',
                    'target': 'scope',
                    'commands': [':CHANnel1:DISPlay ON', ':CHANnel1:SCALe 5'],
                    'required': True,
                },
                {
                    'op': 'atlas.action',
                    'action': 'get_app_config',
                    'args': {'note': '{timebase_s:.3g}'},
                },
            ]
        )
    finally:
        executor.close()
    assert ':TIMebase:MAIN:SCALe 0.0002' in fake.commands
    assert ':CHANnel1:DISPlay ON' in fake.commands
    assert fake.actions == [
        {'action': 'get_app_config', 'timeout': 15.0, 'kwargs': {'note': '0.0002'}}
    ]
    assert fake.sessions_requested == fake.sessions_released == 1


def test_fallback_report_requires_real_conclusion(engine) -> None:
    course = CourseRepository().get('waveform-oscillator')
    ai = AIService()
    context = {'records': [], 'state_brief': '', 'course_title': course['title']}
    draft = '实验目的：掌握振荡电路。\n原理：f0 = 1/(2πRC)，Fu = Uf/Uo。\n数据：频率 1591.55Hz，电压 2.10V，0.70V，12V。\n结论：请在此补充实验结论。'
    failed = ai.grade_report(course, draft, context)
    assert failed['status'] == 'needs_revision'
    assert failed['missing']
    passed = ai.grade_report(course, VALID_REPORT, context)
    assert passed['status'] == 'pass'


def test_courses_are_selectable_and_progress_is_per_course(engine) -> None:
    tmp_path = Path.cwd() / '.tmp' / 'course-repo-test'
    shutil.rmtree(tmp_path, ignore_errors=True)
    tmp_path.mkdir(parents=True, exist_ok=True)
    try:
        repository = CourseRepository(directories=[builtin_course_dir(), tmp_path], write_dir=tmp_path)
        service = _new_service(engine, repository=repository)
        listing = service.list_courses()['result']['courses']
        assert any(item['id'] == 'waveform-oscillator' for item in listing)

        service.reset_experiment()
        service.start_experiment()
        service.mark_microcourse_watched(True)
        service.submit_quiz(QUIZ_OK)
        _complete_checklist(service, 'prepare')
        _complete_checklist(service, 'rc_wire')
        assert _state(service)['current_step'] == 'rc_sweep'

        custom = repository.get('waveform-oscillator')
        custom['id'] = 'oscillator-2'
        custom['title'] = '自定义振荡电路课程'
        imported = service.import_course(custom)
        assert imported['course_id'] == 'oscillator-2'
        assert imported['course']['title'] == '自定义振荡电路课程'
        assert _state(service)['current_step'] == 'intro'
        assert _state(service)['started'] is False
        listing = service.list_courses()['result']['courses']
        assert {item['id'] for item in listing} >= {'waveform-oscillator', 'oscillator-2'}

        service.start_experiment()
        service.mark_microcourse_watched(True)
        service.submit_quiz(QUIZ_OK)
        assert _state(service)['current_step'] == 'prepare'

        back = service.select_course('waveform-oscillator')
        assert back['course_id'] == 'waveform-oscillator'
        assert back['state']['current_step'] == 'rc_sweep'
        assert back['course']['title'] == '波形发生电路设计实验'
    finally:
        shutil.rmtree(tmp_path, ignore_errors=True)
