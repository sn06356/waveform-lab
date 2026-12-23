"""课程驱动的实验流程引擎。

课程内容（步骤、理论值、判定标准、题目、清单、仪器采集配置等）全部来自
``backend/courses/*.json``，本服务只负责通用流程控制、数据校验、真实仪器采集
与持久化。换一门课程只需要增加/替换课程 JSON，不需要修改本文件。
"""

from __future__ import annotations

import ast
import copy
import json
import logging
import math
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from sqlmodel import Session
from uvapi import UV_APP

from .ai_service import AIService
from .atlas_client import AtlasClient
from .operation_engine import OperationExecutor, OperationError
from .course_loader import CourseError, CourseRepository
from ...models.experiment_db_models import ExperimentRecord


LOGGER = logging.getLogger(__name__)

APP_SELECTION_RECORD_ID = 'app:selected_course'

_ALLOWED_FUNCS: Dict[str, Callable[..., Any]] = {
    'abs': abs,
    'min': min,
    'max': max,
    'round': round,
    'sqrt': math.sqrt,
    'pow': pow,
}


class ExperimentError(RuntimeError):
    """实验流程或课程配置错误（直接展示给用户的中文消息）。"""


def _now_iso() -> str:
    """返回带时区的 UTC ISO 时间戳。"""
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _as_float(value: Any, label: str) -> float:
    """把输入转换为有限浮点数，否则抛出 ExperimentError。"""
    if isinstance(value, bool) or value is None:
        raise ExperimentError(f'{label} 必须是数值。')
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ExperimentError(f'{label} 必须是数值。') from exc
    if not math.isfinite(number):
        raise ExperimentError(f'{label} 必须是有限数值。')
    return number


def _round(value: float, digits: Any) -> float:
    """按字段配置的小数位数四舍五入，并规避 -0.0。"""
    try:
        places = max(0, min(12, int(digits)))
    except (TypeError, ValueError):
        places = 2
    result = float(round(float(value), places))
    return 0.0 if result == 0 else result


def _eval_expression(expression: str, variables: Dict[str, float]) -> float:
    """安全求值课程配置中的计算字段表达式（仅允许数字、四则运算和少量函数）。"""
    try:
        tree = ast.parse(expression, mode='eval')
    except SyntaxError as exc:
        raise ExperimentError(f'计算表达式无效：{expression}') from exc

    env: Dict[str, Any] = {'pi': math.pi, 'e': math.e}
    env.update({k: float(v) for k, v in variables.items() if isinstance(v, (int, float)) and not isinstance(v, bool)})

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in env:
                raise ExperimentError(f'计算表达式引用了未知变量：{node.id}')
            return float(env[node.id])
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            operand = walk(node.operand)
            return operand if isinstance(node.op, ast.UAdd) else -operand
        if isinstance(node, ast.BinOp):
            left = walk(node.left)
            right = walk(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise ExperimentError('计算字段时出现除数为零，请检查测量值。')
                return left / right
            if isinstance(node.op, ast.Pow):
                return left ** right
            raise ExperimentError(f'计算表达式使用了不支持的运算符：{expression}')
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ALLOWED_FUNCS:
            if node.keywords:
                raise ExperimentError(f'计算表达式不支持关键字参数：{expression}')
            args = [walk(arg) for arg in node.args]
            try:
                return float(_ALLOWED_FUNCS[node.func.id](*args))
            except Exception as exc:
                raise ExperimentError(f'计算表达式执行失败：{exc}') from exc
        raise ExperimentError(f'计算表达式包含不支持的语法：{expression}')

    value = walk(tree)
    if not math.isfinite(value):
        raise ExperimentError(f'计算字段结果不是有限数值：{expression}')
    return float(value)


class ExperimentService:
    """基于课程 JSON 的通用实验流程服务。"""

    def __init__(
        self,
        engine: Any = None,
        atlas: Any = None,
        ai: Any = None,
        sync_attributes: bool = True,
        repository: Optional[CourseRepository] = None,
    ) -> None:
        """初始化服务；engine 为 None 时在首次访问数据库时连接 UV_APP 引擎。"""
        self._lock = threading.RLock()
        self._engine = engine
        self.atlas = atlas or AtlasClient()
        self.ai = ai or AIService()
        self._sync_attributes_enabled = sync_attributes
        self._repository = repository
        self._course_id: Optional[str] = None

    # ------------------------------------------------------------------
    # 课程仓库与持久化
    # ------------------------------------------------------------------
    @property
    def repository(self) -> CourseRepository:
        """延迟创建课程仓库，避免模块导入时访问平台运行时。"""
        if self._repository is None:
            self._repository = CourseRepository()
        return self._repository

    def _db_engine(self) -> Any:
        """延迟获取数据库引擎并确保表已创建。"""
        if self._engine is None:
            from ...db import ensure_db

            ensure_db()
            self._engine = UV_APP.db_engine
        return self._engine

    def _load_record(self, record_id: str) -> Optional[str]:
        """读取一条 JSON 持久化记录。"""
        with Session(self._db_engine()) as session:
            record = session.get(ExperimentRecord, record_id)
            return record.data if record is not None else None

    def _save_record(self, record_id: str, data: str) -> None:
        """写入或更新一条 JSON 持久化记录。"""
        with Session(self._db_engine()) as session:
            record = session.get(ExperimentRecord, record_id)
            if record is None:
                record = ExperimentRecord(id=record_id, data=data, updated_at=datetime.now(timezone.utc))
            else:
                record.data = data
                record.updated_at = datetime.now(timezone.utc)
            session.add(record)
            session.commit()

    @staticmethod
    def _state_record_id(course_id: str) -> str:
        """返回课程进度记录的 ID。"""
        return f'course:{course_id}'

    def _save_selection(self, course_id: str) -> None:
        """持久化当前选中的课程 ID。"""
        self._save_record(
            APP_SELECTION_RECORD_ID,
            json.dumps({'course_id': course_id, 'updated_at': _now_iso()}, ensure_ascii=False),
        )

    def _load_selected_course_id(self) -> Optional[str]:
        """读取已选课程 ID。"""
        raw = self._load_record(APP_SELECTION_RECORD_ID)
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return None
        course_id = data.get('course_id') if isinstance(data, dict) else None
        return str(course_id) if course_id else None

    def _get_course(self, course_id: str) -> Dict[str, Any]:
        """获取课程，出错时转换为 ExperimentError。"""
        try:
            return self.repository.get(course_id)
        except CourseError as exc:
            raise ExperimentError(f'无法加载课程「{course_id}」：{exc}') from exc

    def _ensure_course_locked(self) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """确保当前有选中课程与对应进度状态，返回 (course, state)。"""
        repository = self.repository
        ids = repository.course_ids()
        if not ids:
            raise ExperimentError('当前没有可用课程，请检查课程目录或重新加载课程。')
        if self._course_id not in ids:
            selected = self._load_selected_course_id()
            if selected not in ids:
                selected = repository.default_course_id()
            self._course_id = selected
            self._save_selection(selected)
        course = self._get_course(self._course_id)
        state = self._load_state(course)
        if state is None:
            state = self._new_state(course)
            self._save_record(self._state_record_id(course['id']), json.dumps(state, ensure_ascii=False))
        return course, state

    def _new_state(self, course: Dict[str, Any]) -> Dict[str, Any]:
        """创建一份全新的课程进度状态。"""
        step_ids = [step['id'] for step in course['steps']]
        return {
            'course_id': course['id'],
            'started': False,
            'started_at': None,
            'current_step': step_ids[0],
            'completed_steps': [],
            'step_passed': {},
            'checks': {},
            'option_checks': {},
            'selections': {},
            'step_data': {},
            'components': {},
            'records': [],
            'current_reading': None,
            'latest_measurement': None,
            'power_on': False,
            'power_voltage': float(course['power']['voltage']),
            'microcourse_watched': False,
            'quiz_passed': False,
            'quiz_attempts': 0,
            'quiz_last_result': None,
            'report': None,
            'chat_log': [],
            'last_message': '',
            'updated_at': _now_iso(),
        }

    def _merge_state(self, course: Dict[str, Any], raw: Any) -> Dict[str, Any]:
        """把持久化的旧状态合并到当前课程默认状态中，保证字段完整。"""
        state = self._new_state(course)
        if isinstance(raw, dict):
            for key, value in raw.items():
                if key in ('work_mode', 'mode'):
                    continue
                if isinstance(value, dict) and isinstance(state.get(key), dict):
                    state[key].update(value)
                else:
                    state[key] = value
        step_ids = [step['id'] for step in course['steps']]
        if state.get('current_step') not in step_ids:
            state['current_step'] = step_ids[0]
        if not isinstance(state.get('completed_steps'), list):
            state['completed_steps'] = []
        state['completed_steps'] = [sid for sid in state['completed_steps'] if sid in step_ids]
        for key in ('step_passed', 'checks', 'option_checks', 'selections', 'step_data', 'components'):
            if not isinstance(state.get(key), dict):
                state[key] = {}
        for key in ('records', 'chat_log'):
            if not isinstance(state.get(key), list):
                state[key] = []
        if not isinstance(state.get('quiz_last_result'), dict):
            state['quiz_last_result'] = None
        if state.get('report') is not None and not isinstance(state.get('report'), dict):
            state['report'] = None
        if not isinstance(state.get('current_reading'), dict):
            state['current_reading'] = None
        raw_entries = [
            state.get('current_reading'),
            state.get('latest_measurement'),
            *(state.get('records') or []),
        ]
        saw_demo = any(
            isinstance(entry, dict) and (entry.get('mode') == 'demo' or entry.get('source') == 'demo')
            for entry in raw_entries
        )

        def normalize_legacy_entry(entry: Any) -> Optional[Dict[str, Any]]:
            if not isinstance(entry, dict):
                return None
            if entry.get('mode') == 'demo' or entry.get('source') == 'demo':
                return None
            clean = dict(entry)
            clean.pop('mode', None)
            if clean.get('source') == 'real':
                clean['source'] = 'atlas'
            if clean.get('waveform_source') == 'preview':
                clean['waveform_source'] = 'none'
                clean['waveforms'] = None
                clean['note'] = str(clean.get('note') or '').replace(
                    '；注：真实读数已获取，但示波器波形读取失败，当前波形仅为示意预览（preview）。',
                    '',
                ).strip()
            return clean

        if isinstance(state.get('current_reading'), dict):
            state['current_reading'] = normalize_legacy_entry(state['current_reading'])
        if isinstance(state.get('latest_measurement'), dict):
            state['latest_measurement'] = normalize_legacy_entry(state['latest_measurement'])
        state['records'] = [
            clean
            for clean in (normalize_legacy_entry(entry) for entry in state['records'])
            if clean is not None
        ]
        if saw_demo:
            state['report'] = None
        return state

    def _load_state(self, course: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """读取课程进度并合并默认值；损坏时记录日志并返回 None。"""
        raw = self._load_record(self._state_record_id(course['id']))
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except (TypeError, ValueError) as exc:
            LOGGER.warning('课程 %s 的进度记录无法解析：%s', course['id'], exc)
            return None
        if not isinstance(data, dict):
            return None
        return self._merge_state(course, data)

    def _persist(self, course: Dict[str, Any], state: Dict[str, Any]) -> None:
        """保存进度并同步属性。"""
        state['updated_at'] = _now_iso()
        self._save_record(self._state_record_id(course['id']), json.dumps(state, ensure_ascii=False))
        self._sync_attributes(course, state)

    def _sync_attributes(self, course: Dict[str, Any], state: Dict[str, Any]) -> None:
        """把当前进度同步到可被 Tron 读取的属性组，失败不影响主流程。"""
        if not self._sync_attributes_enabled:
            return
        try:
            from ...models.experiment_attributes import WaveformLabAttributes

            WaveformLabAttributes().apply_state(course, state)
        except Exception as exc:  # pragma: no cover - 属性同步失败不阻塞
            LOGGER.warning('同步实验属性失败：%s', exc)

    # ------------------------------------------------------------------
    # 课程结构与步骤工具
    # ------------------------------------------------------------------
    @staticmethod
    def _step_ids(course: Dict[str, Any]) -> List[str]:
        """返回课程步骤 ID 列表。"""
        return [step['id'] for step in course['steps']]

    @staticmethod
    def _step_by_id(course: Dict[str, Any], step_id: str) -> Dict[str, Any]:
        """按 ID 查找步骤，不存在时抛出错误。"""
        for step in course['steps']:
            if step['id'] == step_id:
                return step
        raise ExperimentError(f'课程中不存在步骤：{step_id}')

    @staticmethod
    def _graded_steps(course: Dict[str, Any]) -> List[Dict[str, Any]]:
        """返回参与进度统计的步骤（排除 done）。"""
        return [step for step in course['steps'] if step['kind'] != 'done']

    @staticmethod
    def _measurement(step: Dict[str, Any]) -> Dict[str, Any]:
        """返回 measure 步骤的配置对象。"""
        return step.get('measurement') or {}

    @staticmethod
    def _fields(step: Dict[str, Any]) -> List[Dict[str, Any]]:
        """返回测量字段列表。"""
        return list((step.get('measurement') or {}).get('fields') or [])

    @staticmethod
    def _field_map(step: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """返回字段 key 到配置的映射。"""
        return {field['key']: field for field in ExperimentService._fields(step)}

    @staticmethod
    def _manual_checks(step: Dict[str, Any]) -> List[Dict[str, Any]]:
        """返回 measure 步骤的手动确认项。"""
        return list((step.get('measurement') or {}).get('manual_checks') or [])

    @staticmethod
    def _checklist_items(step: Dict[str, Any]) -> List[Dict[str, Any]]:
        """返回 checklist 步骤的检查项。"""
        return list(step.get('items') or [])

    @staticmethod
    def _step_data(state: Dict[str, Any], step_id: str) -> Dict[str, Any]:
        """取得某步骤的附加数据字典。"""
        data = state['step_data'].get(step_id)
        if not isinstance(data, dict):
            data = {}
            state['step_data'][step_id] = data
        return data

    def _public_course(self, course: Dict[str, Any]) -> Dict[str, Any]:
        """返回给前端的课程副本：隐藏预习题答案与解析。"""
        public = copy.deepcopy(course)
        quiz = public.get('quiz')
        if isinstance(quiz, dict):
            questions = quiz.get('questions') or []
            quiz['questions'] = [
                {k: v for k, v in question.items() if k not in ('answer', 'explanation', 'knowledge')}
                for question in questions
            ]
            quiz['total'] = len(questions)
        return public

    def _payload(
        self,
        course: Dict[str, Any],
        state: Dict[str, Any],
        result: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """组装所有 Action 统一返回的状态载荷。"""
        public = self._public_course(course)
        payload: Dict[str, Any] = {
            'course_id': course['id'],
            'course': public,
            'courses': self.repository.list_summaries(),
            'course_errors': self.repository.errors(),
            'state': state,
            'steps': public['steps'],
            'step_ids': self._step_ids(course),
            'theory': public.get('theory'),
            'quiz': public.get('quiz'),
            'microcourse': public.get('microcourse'),
            'report': public.get('report'),
            'diagnostics': public.get('diagnostics') or [],
            'assistant': public.get('assistant') or {},
            'power': public.get('power'),
            'start': public.get('start') or {},
            'tolerance_percent': public['theory']['tolerance_percent'],
        }
        if result is not None:
            payload['result'] = result
        return payload

    # ------------------------------------------------------------------
    # 课程管理
    # ------------------------------------------------------------------
    def get_state(self) -> Dict[str, Any]:
        """返回当前课程的完整状态。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            return self._payload(course, state)

    def get_theory_constants(self) -> Dict[str, Any]:
        """返回包含课程理论值与状态的数据载荷。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            return self._payload(course, state)

    def list_courses(self) -> Dict[str, Any]:
        """列出全部可用课程。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            return self._payload(course, state, result={'courses': self.repository.list_summaries()})

    def select_course(self, course_id: str) -> Dict[str, Any]:
        """切换当前课程并加载该课程自己的进度。"""
        with self._lock:
            ids = self.repository.course_ids()
            if course_id not in ids:
                raise ExperimentError(f'未找到课程：{course_id}')
            course = self._get_course(course_id)
            self._course_id = course_id
            self._save_selection(course_id)
            state = self._load_state(course)
            if state is None:
                state = self._new_state(course)
                self._save_record(self._state_record_id(course_id), json.dumps(state, ensure_ascii=False))
            self._sync_attributes(course, state)
            return self._payload(course, state, result={'course_id': course_id, 'switched': True})

    def reload_courses(self) -> Dict[str, Any]:
        """重新扫描课程目录并返回当前课程状态。"""
        with self._lock:
            try:
                self.repository.reload()
            except CourseError as exc:
                raise ExperimentError(f'重新加载课程失败：{exc}') from exc
            course, state = self._ensure_course_locked()
            self._sync_attributes(course, state)
            return self._payload(
                course,
                state,
                result={'reloaded': True, 'course_id': course['id'], 'errors': self.repository.errors()},
            )

    def import_course(self, course_data: Dict[str, Any]) -> Dict[str, Any]:
        """导入（新增或覆盖）一门课程 JSON 并切换到该课程。"""
        with self._lock:
            if not isinstance(course_data, dict):
                raise ExperimentError('课程内容必须是一个 JSON 对象。')
            try:
                saved = self.repository.save_course(course_data)
            except CourseError as exc:
                raise ExperimentError(f'导入课程失败：{exc}') from exc
            course_id = saved['id']
            self._course_id = course_id
            self._save_selection(course_id)
            course = self._get_course(course_id)
            state = self._load_state(course)
            if state is None:
                state = self._new_state(course)
                self._save_record(self._state_record_id(course_id), json.dumps(state, ensure_ascii=False))
            self._sync_attributes(course, state)
            return self._payload(course, state, result={'imported': True, 'course_id': course_id})

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def start_experiment(self) -> Dict[str, Any]:
        """开始当前课程。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            if not state['started']:
                state['started'] = True
                state['started_at'] = _now_iso()
                state['last_message'] = f'已开始《{course["title"]}》，请按步骤完成。'
                self._persist(course, state)
            return self._payload(course, state, result={'started': True})

    def reset_experiment(self) -> Dict[str, Any]:
        """重置当前课程进度；重置后回到课程第一步。"""
        with self._lock:
            course, _ = self._ensure_course_locked()
            state = self._new_state(course)
            state['last_message'] = '实验进度已重置，请重新开始。'
            self._persist(course, state)
            return self._payload(course, state, result={'reset': True})

    # ------------------------------------------------------------------
    # 前置确认与清单
    # ------------------------------------------------------------------
    @staticmethod
    def _check_store(state: Dict[str, Any], step: Dict[str, Any], option_value: Optional[str]) -> Dict[str, Any]:
        """返回某个步骤/选项对应的勾选状态存储字典。"""
        measurement = ExperimentService._measurement(step)
        if measurement.get('option_set') and option_value is not None:
            per_step = state['option_checks'].setdefault(step['id'], {})
            if not isinstance(per_step, dict):
                per_step = {}
                state['option_checks'][step['id']] = per_step
            option_store = per_step.setdefault(option_value, {})
            if not isinstance(option_store, dict):
                option_store = {}
                per_step[option_value] = option_store
            return option_store
        flat = state['checks'].setdefault(step['id'], {})
        if not isinstance(flat, dict):
            flat = {}
            state['checks'][step['id']] = flat
        return flat

    def _resolve_option(
        self,
        step: Dict[str, Any],
        state: Dict[str, Any],
        option: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        """解析测量步骤的选项（如电阻档位）。"""
        measurement = self._measurement(step)
        option_set = measurement.get('option_set')
        if not option_set:
            return None
        options = option_set.get('options') or []
        if not options:
            raise ExperimentError(f'课程步骤「{step["title"]}」没有配置可选项。')
        if option is not None and str(option) != '':
            for candidate in options:
                if str(candidate['value']) == str(option) or candidate['value'] == option:
                    return candidate
            raise ExperimentError(f'无效的选项：{option}')
        default = option_set.get('default', 'first')
        if default == 'first_unpassed':
            passed = self._step_data(state, step['id']).get('passed_options') or []
            for candidate in options:
                if candidate['value'] not in passed:
                    return candidate
            return options[0]
        if default == 'inherit':
            source = option_set.get('inherit_from')
            saved = state['selections'].get(source) if source else None
            for candidate in options:
                if candidate['value'] == saved:
                    return candidate
        return options[0]

    @staticmethod
    def _remember_selection(step: Dict[str, Any], state: Dict[str, Any], option: Optional[Dict[str, Any]]) -> None:
        """记住测量步骤选择的选项。"""
        if option is not None and ExperimentService._measurement(step).get('option_set'):
            state['selections'][step['id']] = option['value']

    def _require_current(self, course: Dict[str, Any], state: Dict[str, Any], step_id: str) -> Dict[str, Any]:
        """校验实验已开始且 step_id 为当前步骤。"""
        if not state.get('started'):
            raise ExperimentError('请先开始实验，再继续操作。')
        step = self._step_by_id(course, step_id)
        if state['current_step'] != step_id:
            raise ExperimentError(f'只能操作当前步骤「{self._step_by_id(course, state["current_step"])["title"]}」。')
        return step

    def _complete_step(self, course: Dict[str, Any], state: Dict[str, Any], step_id: str) -> None:
        """完成一个步骤并推进到课程中的下一步。"""
        ids = self._step_ids(course)
        step = self._step_by_id(course, step_id)
        if step_id not in state['completed_steps']:
            state['completed_steps'].append(step_id)
        state['step_passed'][step_id] = True
        index = ids.index(step_id)
        if index + 1 < len(ids):
            next_id = ids[index + 1]
            state['current_step'] = next_id
            state['current_reading'] = None
            next_step = self._step_by_id(course, next_id)
            state['last_message'] = f'已完成「{step["title"]}」，下一步：{next_step["title"]}。'
        else:
            state['last_message'] = f'已完成「{step["title"]}」。'

    def _apply_component_check(
        self,
        step: Dict[str, Any],
        state: Dict[str, Any],
        store: Dict[str, Any],
        checked: bool,
    ) -> None:
        """处理更换器件确认项：勾选需先断电并记录器件，取消则清除记录。"""
        replace = self._measurement(step).get('replace_component')
        if not replace:
            return
        key = replace['key']
        target = replace['target']
        if checked:
            if replace.get('power_off_required', True) and state.get('power_on'):
                raise ExperimentError('请先关闭电源，确认断电后再勾选更换器件的确认项。')
            state['components'][key] = target
        else:
            if state['components'].get(key) == target:
                state['components'].pop(key, None)

    def confirm_checklist(
        self,
        step_id: str,
        item_id: str,
        checked: bool = True,
        option: Optional[str] = None,
    ) -> Dict[str, Any]:
        """只记录/取消一个检查项的勾选，不自动推进步骤。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, step_id)
            kind = step['kind']
            if kind == 'checklist':
                items = self._checklist_items(step)
                target = next((item for item in items if item['id'] == item_id), None)
                if target is None:
                    raise ExperimentError(f'当前步骤不存在检查项：{item_id}')
                store = state['checks'].setdefault(step_id, {})
                if not isinstance(store, dict):
                    store = {}
                    state['checks'][step_id] = store
                store[item_id] = bool(checked)
                option_value = None
            elif kind == 'measure':
                items = self._manual_checks(step)
                target = next((item for item in items if item['id'] == item_id), None)
                if target is None:
                    raise ExperimentError(f'当前步骤不存在确认项：{item_id}')
                option_obj = self._resolve_option(step, state, option)
                self._remember_selection(step, state, option_obj)
                option_value = option_obj['value'] if option_obj else None
                store = self._check_store(state, step, option_value)
                replace_cfg = self._measurement(step).get('replace_component') or {}
                replace_check_item = replace_cfg.get('check_item')
                if item_id == replace_check_item:
                    if checked:
                        self._apply_component_check(step, state, store, True)
                    store[item_id] = bool(checked)
                    if not checked:
                        self._apply_component_check(step, state, store, False)
                else:
                    store[item_id] = bool(checked)
            else:
                raise ExperimentError('当前步骤没有可勾选的检查项。')
            state['last_message'] = '已记录勾选状态，请确认所有项目后继续。'
            self._persist(course, state)
            result = {'step_id': step_id, 'item_id': item_id, 'checked': bool(checked), 'option': option_value}
            return self._payload(course, state, result=result)

    def complete_checklist(self, step_id: str) -> Dict[str, Any]:
        """检查 checklist 步骤所有必填项都勾选后，推进到下一步。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, step_id)
            if step['kind'] != 'checklist':
                raise ExperimentError('当前步骤不是确认清单。')
            store = state['checks'].get(step_id) or {}
            if not isinstance(store, dict):
                store = {}
            missing = [item['label'] for item in self._checklist_items(step) if item.get('required', True) and not store.get(item['id'])]
            if missing:
                raise ExperimentError('还有未确认的项目：' + '；'.join(missing))
            self._complete_step(course, state, step_id)
            self._persist(course, state)
            return self._payload(
                course,
                state,
                result={'step_id': step_id, 'completed': True, 'next_step': state['current_step']},
            )

    def replace_component(
        self,
        step_id: str,
        component_key: str,
        target: str,
        power_off: bool = True,
        confirmed: bool = True,
        option: Optional[str] = None,
    ) -> Dict[str, Any]:
        """确认已断电并完成器件更换（同时勾选对应的确认项）。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, step_id)
            if step['kind'] != 'measure':
                raise ExperimentError('当前步骤不支持更换器件。')
            replace = self._measurement(step).get('replace_component')
            if not replace:
                raise ExperimentError('当前步骤没有配置器件更换。')
            if replace['key'] != component_key or replace['target'] != target:
                raise ExperimentError('要更换的器件与课程配置不一致。')
            if not confirmed:
                raise ExperimentError('请先确认已完成断电和器件更换。')
            if replace.get('power_off_required', True) and (not power_off or state.get('power_on')):
                raise ExperimentError('更换器件前必须先关闭电源。')
            option_obj = self._resolve_option(step, state, option)
            self._remember_selection(step, state, option_obj)
            option_value = option_obj['value'] if option_obj else None
            store = self._check_store(state, step, option_value)
            self._apply_component_check(step, state, store, True)
            check_item = replace.get('check_item')
            if check_item:
                store[check_item] = True
            state['last_message'] = f'已确认更换器件：{replace.get("label", component_key)} → {target}。'
            self._persist(course, state)
            return self._payload(
                course,
                state,
                result={'replaced': True, 'component': component_key, 'target': target, 'option': option_value},
            )

    # ------------------------------------------------------------------
    # 微课与预习题
    # ------------------------------------------------------------------
    def mark_microcourse_watched(self, watched: bool = True) -> Dict[str, Any]:
        """记录微课确认勾选；若课程 intro 不要求预习题则直接完成。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, 'intro')
            if step['kind'] != 'intro':
                raise ExperimentError('当前步骤不是课程导学。')
            state['microcourse_watched'] = bool(watched)
            state['last_message'] = '已确认观看微课，请完成预习题。' if watched else '已取消微课确认。'
            if watched and not step.get('quiz', True):
                self._complete_step(course, state, 'intro')
            self._persist(course, state)
            return self._payload(course, state, result={'watched': bool(watched)})

    def submit_quiz(self, answers: List[int]) -> Dict[str, Any]:
        """提交预习题答案；达到课程通过率则完成导学步骤，否则给出讲解。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, 'intro')
            if step['kind'] != 'intro' or not step.get('quiz', True):
                raise ExperimentError('当前步骤没有预习题。')
            quiz = course.get('quiz')
            if not quiz:
                raise ExperimentError('课程缺少预习题配置。')
            if step.get('microcourse', True) and not state.get('microcourse_watched'):
                raise ExperimentError('请先观看并勾选确认仪器正确使用微课，再提交预习题。')
            questions = quiz['questions']
            if not isinstance(answers, (list, tuple)):
                raise ExperimentError('答案必须是选项下标列表。')
            if len(answers) != len(questions):
                raise ExperimentError(f'请回答全部 {len(questions)} 道预习题。')
            parsed: List[int] = []
            for index, answer in enumerate(answers):
                if isinstance(answer, bool) or not isinstance(answer, (int, float)) or int(answer) != answer:
                    raise ExperimentError(f'第 {index + 1} 题答案格式不正确。')
                choice = int(answer)
                if choice < 0 or choice >= len(questions[index]['options']):
                    raise ExperimentError(f'第 {index + 1} 题选项下标无效。')
                parsed.append(choice)
            wrong: List[Dict[str, Any]] = []
            correct = 0
            for question, choice in zip(questions, parsed):
                if choice == int(question['answer']):
                    correct += 1
                else:
                    wrong.append(
                        {
                            'id': question['id'],
                            'topic': question.get('topic', ''),
                            'question': question['question'],
                            'options': list(question['options']),
                            'selected_index': choice,
                            'selected_text': question['options'][choice],
                            'correct_index': int(question['answer']),
                            'correct_text': question['options'][int(question['answer'])],
                            'explanation': question.get('explanation', ''),
                            'knowledge': question.get('knowledge', ''),
                        }
                    )
            total = len(questions)
            pass_percent = float(quiz.get('pass_percent', 60))
            percent = round(correct * 100.0 / total, 2) if total else 0.0
            passed = total > 0 and correct * 100.0 >= pass_percent * total - 1e-9
            explanation = ''
            explanation_source = 'local'
            if wrong:
                explanation, explanation_source = self.ai.explain_quiz(course, wrong)
            elif passed:
                explanation = f'全部答对，预习题已通过（{correct}/{total}）。'
            state['quiz_attempts'] = int(state.get('quiz_attempts') or 0) + 1
            result: Dict[str, Any] = {
                'passed': passed,
                'correct': correct,
                'total': total,
                'percent': percent,
                'pass_percent': pass_percent,
                'wrong_questions': wrong,
                'explanation': explanation,
                'explanation_source': explanation_source,
                'attempt': state['quiz_attempts'],
            }
            state['quiz_last_result'] = result
            if passed:
                state['quiz_passed'] = True
                self._complete_step(course, state, 'intro')
                state['last_message'] = f'预习题已通过（{percent:g}%），进入下一步。'
            else:
                state['last_message'] = f'预习题得分 {percent:g}%，未达到 {pass_percent:g}%，请复习后重新作答。'
            result['next_step'] = state['current_step']
            self._persist(course, state)
            return self._payload(course, state, result=result)

    # ------------------------------------------------------------------
    # 理论值、读数与测量
    # ------------------------------------------------------------------
    def _theory_for(self, step: Dict[str, Any], option: Optional[Dict[str, Any]]) -> Dict[str, float]:
        """取得当前选项对应的固定理论值（数值型）。"""
        measurement = self._measurement(step)
        raw = option.get('theory') if option else measurement.get('theory')
        if not raw:
            raise ExperimentError(f'课程步骤「{step["title"]}」缺少理论值配置。')
        theory: Dict[str, float] = {}
        for key, value in raw.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                theory[key] = float(value)
        return theory

    def _compute_fields(
        self,
        course: Dict[str, Any],
        step: Dict[str, Any],
        values: Dict[str, float],
    ) -> Dict[str, float]:
        """按课程配置计算 computed 字段，返回包含原始字段与计算字段的字典。"""
        measurement = self._measurement(step)
        computed_specs = measurement.get('computed') or []
        if not computed_specs:
            return dict(values)
        field_map = self._field_map(step)
        constants: Dict[str, float] = {}
        for constant in (course.get('theory') or {}).get('constants') or []:
            value = constant.get('value')
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                constants[str(constant.get('key', ''))] = float(value)
        result = dict(values)
        for spec in computed_specs:
            expression = str(spec.get('expression', '')).strip()
            if not expression:
                raise ExperimentError(f'计算字段「{spec.get("label", spec.get("key"))}」缺少表达式。')
            env: Dict[str, float] = {**constants, **result}
            value = _eval_expression(expression, env)
            field_spec = field_map.get(spec['key'], {})
            digits = spec.get('digits', field_spec.get('digits', 2))
            result[spec['key']] = _round(value, digits)
        return result

    def _finalize_values(
        self,
        course: Dict[str, Any],
        step: Dict[str, Any],
        raw_values: Dict[str, Any],
    ) -> Dict[str, float]:
        """校验并舍入原始测量字段，再计算 computed 字段。"""
        values: Dict[str, float] = {}
        for field in self._fields(step):
            key = field['key']
            if field.get('computed'):
                continue
            if key in raw_values and raw_values[key] is not None:
                value = _as_float(raw_values[key], field.get('label', key))
                if 'min_exclusive' in field and value <= float(field['min_exclusive']):
                    raise ExperimentError(f'{field.get("label", key)} 必须大于 {field["min_exclusive"]}{field.get("unit", "")}。')
                values[key] = _round(value, field.get('digits', 2))
            elif field.get('required', True):
                raise ExperimentError(f'缺少必填测量值：{field.get("label", key)}（{key}）')
        result = self._compute_fields(course, step, values)
        for field in self._fields(step):
            if field.get('required', True) and field['key'] not in result:
                raise ExperimentError(f'缺少必填测量值：{field.get("label", field["key"])}（{field["key"]}）')
        return result

    @staticmethod
    def _deviations(
        course: Dict[str, Any],
        step: Dict[str, Any],
        values: Dict[str, float],
        theory: Dict[str, float],
    ) -> Dict[str, float]:
        """计算各字段相对理论值的百分比偏差。"""
        deviations: Dict[str, float] = {}
        for key, value in values.items():
            if key not in theory:
                continue
            base = theory[key]
            if abs(base) < 1e-15:
                deviation = 0.0 if abs(value) < 1e-15 else 100.0
            else:
                deviation = abs((value - base) / base) * 100.0
            deviations[key] = round(deviation, 2)
        return deviations

    @staticmethod
    def _within_tolerance(
        course: Dict[str, Any],
        step: Dict[str, Any],
        deviations: Dict[str, float],
    ) -> bool:
        """判断偏差是否全部在课程容差内（skip_tolerance 步骤直接通过）。"""
        measurement = ExperimentService._measurement(step)
        if measurement.get('skip_tolerance'):
            return True
        tolerance = float((course.get('theory') or {}).get('tolerance_percent', 10.0))
        return all(deviation <= tolerance + 1e-9 for deviation in deviations.values())

    # ------------------------------------------------------------------
    # 真实仪器采集（课程驱动的通用操作执行器）
    # ------------------------------------------------------------------
    def _operation_variables(
        self,
        course: Dict[str, Any],
        state: Dict[str, Any],
        theory: Optional[Dict[str, Any]] = None,
        option: Optional[Dict[str, Any]] = None,
        power_voltage: Optional[float] = None,
    ) -> Dict[str, Any]:
        """构造课程操作变量（常量、理论值、选项、电源与当前状态）。"""
        theory_cfg = course.get('theory') or {}
        constants: Dict[str, Any] = {}
        for item in theory_cfg.get('constants') or []:
            value = item.get('value')
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                constants[str(item.get('key'))] = value
        power_cfg = course.get('power') or {}
        if power_voltage is not None:
            voltage = float(power_voltage)
        elif state.get('power_voltage') is not None:
            voltage = float(state['power_voltage'])
        else:
            voltage = float(power_cfg.get('voltage', 12.0))
        option_vars: Dict[str, Any] = {}
        if isinstance(option, dict):
            option_vars.update(option.get('theory') or {})
            option_vars['value'] = option.get('value', '')
            option_vars['label'] = option.get('label', '')
        return {
            'constants': constants,
            'settings': {},
            'theory': dict(theory or {}),
            'option': option_vars,
            'power': {
                'voltage': voltage,
                'max_voltage': float(power_cfg.get('max_voltage', 24.0)),
                'label': power_cfg.get('label', ''),
            },
            'state': state,
            'course': course,
        }

    def _run_course_action(
        self,
        course: Dict[str, Any],
        state: Dict[str, Any],
        action_id: str,
        *,
        theory: Optional[Dict[str, Any]] = None,
        option: Optional[Dict[str, Any]] = None,
        power_voltage: Optional[float] = None,
    ) -> Dict[str, Any]:
        """执行课程声明的仪器操作序列。"""
        action = (course.get('actions') or {}).get(action_id)
        if not action:
            raise ExperimentError(f'课程未定义仪器操作：{action_id}')
        variables = self._operation_variables(
            course,
            state,
            theory=theory,
            option=option,
            power_voltage=power_voltage,
        )
        executor = OperationExecutor(self.atlas, course, variables)
        try:
            return executor.run_action(action)
        except OperationError as exc:
            raise ExperimentError(str(exc)) from exc
        finally:
            executor.close()

    def _acquire_real_measurement(
        self,
        course: Dict[str, Any],
        state: Dict[str, Any],
        step: Dict[str, Any],
        option: Optional[Dict[str, Any]],
        theory: Dict[str, float],
    ) -> Dict[str, Any]:
        """按课程 plans/operations 从真实仪器采集数据与波形。"""
        measurement = self._measurement(step)
        variables = self._operation_variables(course, state, theory=theory, option=option)
        executor = OperationExecutor(self.atlas, course, variables)
        try:
            return executor.acquire(measurement)
        except OperationError as exc:
            raise ExperimentError(str(exc)) from exc
        finally:
            executor.close()

    def _validate_measurement_ready(
        self,
        course: Dict[str, Any],
        step: Dict[str, Any],
        state: Dict[str, Any],
        option: Optional[Dict[str, Any]],
    ) -> None:
        """校验测量前置条件：电源、必换器件与全部手动确认项。"""
        measurement = self._measurement(step)
        power = course.get('power') or {}
        if measurement.get('power_required') and not state.get('power_on'):
            voltage = power.get('voltage', 12)
            label = power.get('label') or '直流稳压电源'
            raise ExperimentError(f'请先接通电源（{label}，±{voltage:g}V），再读取数据。')
        option_value = option['value'] if option else None
        store = self._check_store(state, step, option_value)
        missing: List[str] = []
        for item in self._manual_checks(step):
            if item.get('required', True) and not store.get(item['id']):
                missing.append(item['label'])
        replace = measurement.get('replace_component')
        for key, target in (measurement.get('required_components') or {}).items():
            if state['components'].get(key) != target:
                label = replace.get('title') if replace and replace.get('key') == key else f'器件 {key}'
                missing.append(f'请先完成器件更换：{label} → {target}')
        if missing:
            raise ExperimentError('读取数据前请先完成以下操作并勾选确认：' + '；'.join(missing))

    def read_measurement(self, step_id: str, option: Optional[str] = None) -> Dict[str, Any]:
        """校验前置条件并读取当前测量步骤的 Atlas 仪器数据。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, step_id)
            if step['kind'] != 'measure':
                raise ExperimentError('当前步骤不是测量步骤。')
            option_obj = self._resolve_option(step, state, option)
            self._remember_selection(step, state, option_obj)
            option_value = option_obj['value'] if option_obj else None
            self._validate_measurement_ready(course, step, state, option_obj)
            theory = self._theory_for(step, option_obj)
            measurement = self._measurement(step)
            waveform_source = 'none'
            acquired = self._acquire_real_measurement(course, state, step, option_obj, theory)
            raw_values = acquired['raw_values']
            values = self._finalize_values(course, step, raw_values)
            waveforms = acquired.get('waveforms')
            if waveforms:
                waveform_source = 'atlas'
            source = 'atlas'
            instrument_label = acquired.get('instrument_label') or 'Atlas 真实仪器'
            note = acquired.get('note') or ''
            deviations = self._deviations(course, step, values, theory)
            within_tolerance = self._within_tolerance(course, step, deviations)
            tolerance = float((course.get('theory') or {}).get('tolerance_percent', 10.0))
            fields = [
                {
                    'key': field['key'],
                    'label': field.get('label', field['key']),
                    'unit': field.get('unit', ''),
                    'digits': field.get('digits', 2),
                    'required': field.get('required', True),
                    'computed': bool(field.get('computed')),
                }
                for field in self._fields(step)
            ]
            reading: Dict[str, Any] = {
                'step_id': step['id'],
                'step_title': step['title'],
                'measure_title': measurement.get('measure_title') or step['title'],
                'option': option_value,
                'option_label': option_obj.get('label') if option_obj else None,
                'values': values,
                'theory': theory,
                'deviations': deviations,
                'within_tolerance': within_tolerance,
                'tolerance_percent': tolerance,
                'fields': fields,
                'source': source,
                'waveform_source': waveform_source,
                'waveforms': waveforms,
                'instrument_label': instrument_label,
                'note': note.strip(),
                'read_at': _now_iso(),
            }
            state['current_reading'] = reading
            state['last_message'] = '已读取当前步骤数据，请核对后提交。'
            self._persist(course, state)
            return self._payload(course, state, result={'reading': reading})

    def submit_measurement(
        self,
        step_id: str,
        values: Dict[str, Any],
        option: Optional[str] = None,
        note: str = '',
    ) -> Dict[str, Any]:
        """提交测量数据并按课程理论值与容差判定是否通过。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, step_id)
            if step['kind'] != 'measure':
                raise ExperimentError('当前步骤不是测量步骤。')
            option_obj = self._resolve_option(step, state, option)
            self._remember_selection(step, state, option_obj)
            option_value = option_obj['value'] if option_obj else None
            reading = state.get('current_reading')
            if not isinstance(reading, dict) or reading.get('step_id') != step_id:
                raise ExperimentError('请先读取当前步骤的测量数据，再进行提交。')
            if reading.get('option') != option_value:
                raise ExperimentError('当前读取的数据与所选选项不一致，请重新读取后再提交。')
            if not isinstance(values, dict):
                raise ExperimentError('测量值必须是字段到数值的映射。')
            raw_values: Dict[str, Any] = {}
            for field in self._fields(step):
                if field.get('computed'):
                    continue
                key = field['key']
                if key in values and values[key] is not None and values[key] != '':
                    raw_values[key] = values[key]
                elif field.get('required', True):
                    raise ExperimentError(f'缺少必填测量值：{field.get("label", key)}')
            submitted = self._finalize_values(course, step, raw_values)
            theory = self._theory_for(step, option_obj)
            deviations = self._deviations(course, step, submitted, theory)
            within_tolerance = self._within_tolerance(course, step, deviations)
            measurement = self._measurement(step)
            skipped_tolerance = bool(measurement.get('skip_tolerance'))
            passed = bool(within_tolerance or skipped_tolerance)
            tolerance = float((course.get('theory') or {}).get('tolerance_percent', 10.0))
            fields = [
                {
                    'key': field['key'],
                    'label': field.get('label', field['key']),
                    'unit': field.get('unit', ''),
                    'digits': field.get('digits', 2),
                    'computed': bool(field.get('computed')),
                }
                for field in self._fields(step)
            ]
            record: Dict[str, Any] = {
                'id': uuid.uuid4().hex[:12],
                'step_id': step['id'],
                'step_title': step['title'],
                'measure_title': measurement.get('measure_title') or step['title'],
                'option': option_value,
                'option_label': option_obj.get('label') if option_obj else None,
                'values': submitted,
                'theory': theory,
                'deviations': deviations,
                'within_tolerance': within_tolerance,
                'passed': passed,
                'tolerance_percent': tolerance,
                'skipped_tolerance': skipped_tolerance,
                'fields': fields,
                'source': reading.get('source', 'atlas'),
                'waveform_source': reading.get('waveform_source', 'none'),
                'note': str(note or '').strip(),
                'recorded_at': _now_iso(),
            }
            state['latest_measurement'] = record
            if not passed:
                state['current_reading'] = None
                message = f'测量结果相对理论值的偏差超过 ±{tolerance:g}%（或存在明显偏差字段），请检查后重新读取。'
                state['last_message'] = message
                result = {
                    'passed': False,
                    'record': record,
                    'deviations': deviations,
                    'within_tolerance': within_tolerance,
                    'message': message,
                    'diagnostics': course.get('diagnostics') or [],
                }
                self._persist(course, state)
                return self._payload(course, state, result=result)
            state['records'].append(record)
            remaining: List[str] = []
            option_set = measurement.get('option_set')
            if option_set and option_set.get('require_all') and option_obj is not None:
                data = self._step_data(state, step_id)
                passed_options = list(data.get('passed_options') or [])
                if option_obj['value'] not in passed_options:
                    passed_options.append(option_obj['value'])
                data['passed_options'] = passed_options
                remaining = [option['value'] for option in option_set.get('options') or [] if option['value'] not in passed_options]
                if remaining:
                    message = f'已完成 {option_obj["label"]} 的测量，还需完成：{"、".join(remaining)}。'
                    state['last_message'] = message
                    result = {
                        'passed': True,
                        'record': record,
                        'deviations': deviations,
                        'within_tolerance': within_tolerance,
                        'message': message,
                        'next_step': state['current_step'],
                        'requires_more_options': remaining,
                    }
                    state['current_reading'] = None
                    self._persist(course, state)
                    return self._payload(course, state, result=result)
            state['current_reading'] = None
            self._complete_step(course, state, step_id)
            message = f'测量数据已通过并记录，进入下一步：{self._step_by_id(course, state["current_step"])["title"]}。'
            if skipped_tolerance:
                message = '测量数据已记录（本步骤不设偏差门槛）。' + (f'进入下一步：{self._step_by_id(course, state["current_step"])["title"]}。' if state['current_step'] != step_id else '')
            state['last_message'] = message
            result = {
                'passed': True,
                'record': record,
                'deviations': deviations,
                'within_tolerance': within_tolerance,
                'message': message,
                'next_step': state['current_step'],
            }
            self._persist(course, state)
            return self._payload(course, state, result=result)

    # ------------------------------------------------------------------
    # 电源
    # ------------------------------------------------------------------
    def power_supply_control(self, on: bool, voltage: Optional[float] = None) -> Dict[str, Any]:
        """控制电源通断（通过 Atlas 下发 SCPI）。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            if not state.get('started'):
                raise ExperimentError('请先开始实验，再操作电源。')
            power = course.get('power') or {}
            target = _as_float(voltage if voltage is not None else power.get('voltage', 12), '电源电压')
            max_voltage = float(power.get('max_voltage', 24))
            if target <= 0 or target > max_voltage:
                raise ExperimentError(f'电源电压绝对值必须在 0~{max_voltage:g}V 之间（实验推荐 {power.get("voltage", 12):g}V）。')
            state_on = bool(on)
            power_cfg = course.get('power') or {}
            action_key = 'on_action' if state_on else 'off_action'
            action_id = power_cfg.get(action_key)
            if not action_id:
                raise ExperimentError(f'课程未配置电源控制操作（power.{action_key}），无法操作电源。')
            self._run_course_action(
                course,
                state,
                str(action_id),
                power_voltage=target if state_on else None,
            )
            state['power_on'] = state_on
            if state_on:
                state['power_voltage'] = target
                state['last_message'] = f'已接通电源：{power.get("label", "直流稳压电源")}（±{target:g}V）。'
            else:
                state['last_message'] = '已关闭电源。'
            self._persist(course, state)
            return self._payload(
                course,
                state,
                result={'power_on': state_on, 'voltage': target if state_on else float(state.get('power_voltage', target))},
            )

    def run_course_action(
        self,
        action_id: str,
        option: Optional[str] = None,
        confirmed: bool = True,
    ) -> Dict[str, Any]:
        """执行课程 actions 中声明的通用仪器操作（电源动作同步电源状态）。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            if not state.get('started'):
                raise ExperimentError('请先开始实验，再执行课程操作。')
            actions = course.get('actions') or {}
            action = actions.get(action_id)
            if not isinstance(action, dict):
                raise ExperimentError(f'课程未定义操作：{action_id}')
            if action.get('confirm') and not confirmed:
                raise ExperimentError(f'执行操作「{action.get("label", action_id)}」前需要确认。')
            power_cfg = course.get('power') or {}
            if action_id == power_cfg.get('on_action'):
                return self.power_supply_control(True, voltage=power_cfg.get('voltage', 12))
            if action_id == power_cfg.get('off_action'):
                return self.power_supply_control(False)
            step = self._step_by_id(course, state['current_step'])
            option_obj = self._resolve_option(step, state, option) if step.get('kind') == 'measure' else None
            theory = self._theory_for(step, option_obj) if option_obj is not None else {}
            result = self._run_course_action(course, state, action_id, theory=theory, option=option_obj)
            state['last_message'] = f'已执行操作：{action.get("label", action_id)}。'
            self._persist(course, state)
            return self._payload(
                course,
                state,
                result={
                    'action_id': action_id,
                    'label': action.get('label', action_id),
                    **result,
                },
            )

    # ------------------------------------------------------------------
    # 报告与 AI
    # ------------------------------------------------------------------
    @staticmethod
    def _format_number(value: Any, digits: int = 2, unit: str = '') -> str:
        """把数值格式化为带单位文本。"""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return f'{value}{unit}'
        places = max(0, min(12, int(digits)))
        text = f'{number:.{places}f}'
        return f'{text} {unit}'.strip() if unit else text

    def _state_brief(self, course: Dict[str, Any], state: Dict[str, Any]) -> str:
        """生成给 AI 使用的课程进度摘要（不包含任何硬编码课程内容）。"""
        current = self._step_by_id(course, state['current_step'])
        graded = self._graded_steps(course)
        completed_graded = [sid for sid in state.get('completed_steps', []) if sid in {step['id'] for step in graded}]
        parts = [
            f'课程：{course["title"]}',
            f'当前步骤：{current["title"]}',
            f'已完成 {len(completed_graded)}/{len(graded)} 个步骤',
        ]
        parts.append(f'电源：{"已接通" if state.get("power_on") else "未接通"}')
        if state.get('components'):
            parts.append('已更换器件：' + '、'.join(f'{k}={v}' for k, v in state['components'].items()))
        latest = state.get('latest_measurement')
        if isinstance(latest, dict) and latest.get('values'):
            fields = {field['key']: field for field in latest.get('fields') or []}
            pieces = []
            for key, value in latest['values'].items():
                field = fields.get(key, {})
                pieces.append(f'{field.get("label", key)}={self._format_number(value, field.get("digits", 2), field.get("unit", ""))}')
            parts.append(f'最近测量（{latest.get("step_title", "")}）：' + '，'.join(pieces))
        if state.get('last_message'):
            parts.append(f'最近提示：{state["last_message"]}')
        return '；'.join(parts)

    def _report_context(self, course: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
        """构造报告批改/草稿所需的课程与记录上下文。"""
        return {
            'course_id': course['id'],
            'course_title': course['title'],
            'theory': course.get('theory') or {},
            'power': course.get('power') or {},
            'records': state.get('records') or [],
            'report': state.get('report'),
            'current_step': state.get('current_step'),
            'state_brief': self._state_brief(course, state),
            'report_config': course.get('report') or {},
            'latest_measurement': state.get('latest_measurement'),
        }

    def _build_report_draft(self, course: Dict[str, Any], state: Dict[str, Any]) -> str:
        """根据课程配置与已记录数据生成实验报告草稿 Markdown。"""
        report = course.get('report') or {}
        theory_cfg = course.get('theory') or {}
        tolerance = float(theory_cfg.get('tolerance_percent', 10.0))
        lines: List[str] = [f'# {report.get("title", course["title"] + " 实验报告")}', '']
        if report.get('purpose'):
            lines.extend(['## 实验目的', '', str(report['purpose']), ''])
        principles = report.get('principles') or []
        if principles:
            lines.extend(['## 实验原理', ''])
            for principle in principles:
                lines.append(str(principle))
                lines.append('')
        lines.extend(['## 理论值与标准要求', ''])
        for constant in theory_cfg.get('constants') or []:
            unit = constant.get('unit', '')
            value = self._format_number(constant.get('value'), constant.get('digits', 4), unit)
            lines.append(f'- {constant.get("label", constant.get("key"))}：{value}')
        for formula in theory_cfg.get('formulas') or []:
            note = formula.get('note')
            suffix = f'（{note}）' if note else ''
            lines.append(f'- {formula.get("label", formula.get("id"))}：{formula.get("expression", "")}{suffix}')
        lines.append(f'- 判定容差：测量值相对理论值的偏差不超过 ±{tolerance:g}%（课程中另有说明的步骤除外）。')
        lines.append('')
        measure_steps = [step for step in course['steps'] if step['kind'] == 'measure']
        if measure_steps:
            lines.extend(['## 步骤理论值', ''])
            for step in measure_steps:
                measurement = self._measurement(step)
                option_set = measurement.get('option_set')
                if option_set:
                    lines.append(f'### {step["title"]}')
                    for option in option_set.get('options') or []:
                        option_theory = option.get('theory') or {}
                        values = []
                        field_map = self._field_map(step)
                        for key, value in option_theory.items():
                            field = field_map.get(key, {})
                            values.append(f'{field.get("label", key)}={self._format_number(value, field.get("digits", 2), field.get("unit", ""))}')
                        lines.append(f'- {option.get("label", option.get("value"))}：' + '，'.join(values))
                    lines.append('')
                elif measurement.get('theory'):
                    lines.append(f'### {step["title"]}')
                    values = []
                    field_map = self._field_map(step)
                    for key, value in measurement['theory'].items():
                        field = field_map.get(key, {})
                        values.append(f'{field.get("label", key)}={self._format_number(value, field.get("digits", 2), field.get("unit", ""))}')
                    lines.append('- ' + '，'.join(values))
                    lines.append('')
        lines.extend(['## 测量数据', ''])
        records = state.get('records') or []
        if not records:
            lines.extend(['_暂无测量数据，请完成各测量步骤后重新生成草稿。_', ''])
        for index, record in enumerate(records, start=1):
            title = record.get('measure_title') or record.get('step_title') or '测量'
            option_label = record.get('option_label')
            heading = f'### {index}. {title}' + (f'（{option_label}）' if option_label else '')
            lines.extend([heading, ''])
            lines.append('| 测量项目 | 实测值 | 理论值 | 偏差 | 结果 |')
            lines.append('| --- | --- | --- | --- | --- |')
            field_map = {field['key']: field for field in record.get('fields') or []}
            values = record.get('values') or {}
            theory = record.get('theory') or {}
            deviations = record.get('deviations') or {}
            for key, value in values.items():
                field = field_map.get(key, {})
                digits = field.get('digits', 2)
                unit = field.get('unit', '')
                measured_text = self._format_number(value, digits, unit)
                theory_text = self._format_number(theory[key], digits, unit) if key in theory else '—'
                deviation = deviations.get(key)
                deviation_text = f'{float(deviation):.2f}%' if isinstance(deviation, (int, float)) else '—'
                if record.get('skipped_tolerance'):
                    outcome = '已记录'
                elif deviation is None:
                    outcome = '—'
                else:
                    outcome = '通过' if float(deviation) <= tolerance + 1e-9 else '超差'
                lines.append(f'| {field.get("label", key)} | {measured_text} | {theory_text} | {deviation_text} | {outcome} |')
            lines.append('')
            if record.get('note'):
                lines.extend([f'备注：{record["note"]}', ''])
        lines.extend(['## 实验结论', '', report.get('conclusion_placeholder') or '请结合测量数据与理论值撰写实验结论。', ''])
        return '\n'.join(lines).strip() + '\n'

    def get_report_context(self) -> Dict[str, Any]:
        """返回报告批改所需的上下文（放在 result.context 中）。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            return self._payload(course, state, result={'context': self._report_context(course, state)})

    def get_report_draft(self) -> Dict[str, Any]:
        """返回根据课程与已记录数据生成的报告草稿。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            draft = self._build_report_draft(course, state)
            return self._payload(course, state, result={'draft': draft})

    def submit_report(self, content: str) -> Dict[str, Any]:
        """提交报告，由 AI（或课程规则回退）批改；通过后完成课程。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            step = self._require_current(course, state, 'report')
            if step['kind'] != 'report':
                raise ExperimentError('当前步骤不是报告提交步骤。')
            if not isinstance(content, str) or not content.strip():
                raise ExperimentError('报告内容不能为空。')
            text = content.strip()
            context = self._report_context(course, state)
            try:
                grade = self.ai.grade_report(course, text, context)
            except Exception as exc:  # AI 服务异常时仍不应丢失报告提交
                LOGGER.warning('报告批改失败，使用本地规则：%s', exc)
                grade = self.ai.fallback_grade_report(course, text)
            if not isinstance(grade, dict):
                grade = {'status': 'needs_revision', 'score': 50, 'summary': '批改结果格式异常，请稍后重试。', 'comments': [], 'missing': [], 'source': 'fallback'}
            status = grade.get('status') if grade.get('status') in ('pass', 'needs_revision') else 'needs_revision'
            passed = status == 'pass'
            try:
                score = float(grade.get('score', 100 if passed else 55))
            except (TypeError, ValueError):
                score = 100.0 if passed else 55.0
            comments = grade.get('comments') if isinstance(grade.get('comments'), list) else []
            missing = grade.get('missing') if isinstance(grade.get('missing'), list) else []
            previous_round = 0
            if isinstance(state.get('report'), dict):
                previous_round = int(state['report'].get('round') or 0)
            state['report'] = {
                'content': text,
                'status': status,
                'passed': passed,
                'score': score,
                'summary': str(grade.get('summary') or ''),
                'comments': [str(item) for item in comments],
                'missing': [str(item) for item in missing],
                'source': str(grade.get('source') or 'local'),
                'round': previous_round + 1,
                'submitted_at': _now_iso(),
            }
            if passed:
                self._complete_step(course, state, 'report')
                state['last_message'] = '报告已通过批改，实验完成！'
            else:
                state['last_message'] = '报告已提交，请根据批改意见补充后重新提交。'
            self._persist(course, state)
            return self._payload(course, state, result={'passed': passed, 'grade': state['report']})

    def ask_tron(self, question: str, context: str = '') -> Dict[str, Any]:
        """通过课程知识库/Tron 回答学生问题，并记录到聊天历史。"""
        with self._lock:
            course, state = self._ensure_course_locked()
            text = str(question or '').strip()
            if not text:
                raise ExperimentError('请输入要提问的内容。')
            brief = self._state_brief(course, state)
            answer, source = self.ai.answer_question(course, text, str(context or ''), brief)
            history = state.setdefault('chat_log', [])
            history.append({'role': 'user', 'text': text, 'at': _now_iso()})
            history.append({'role': 'assistant', 'text': answer, 'source': source, 'at': _now_iso()})
            if len(history) > 60:
                state['chat_log'] = history[-60:]
            self._persist(course, state)
            return self._payload(course, state, result={'question': text, 'answer': answer, 'source': source})

    # ------------------------------------------------------------------
    # Atlas 仪器管理
    # ------------------------------------------------------------------
    def list_atlas_instruments(self) -> Dict[str, Any]:
        """通过 Atlas Action 列出仪器与汇总。"""
        try:
            instruments = self.atlas.list_instruments()
            summary = self.atlas.summary()
            return {'success': True, 'instruments': instruments, 'summary': summary, 'error': ''}
        except Exception as exc:
            return {'success': False, 'instruments': [], 'summary': {}, 'error': str(exc)}

    def test_atlas_instrument(self, device_key: str) -> Dict[str, Any]:
        """通过 Atlas Action 测试指定仪器连接。"""
        key = str(device_key or '').strip()
        if not key:
            return {'success': False, 'result': None, 'error': '缺少仪器标识。'}
        try:
            result = self.atlas.test_instrument(key)
            return {'success': True, 'result': result, 'error': ''}
        except Exception as exc:
            return {'success': False, 'result': None, 'error': str(exc)}
