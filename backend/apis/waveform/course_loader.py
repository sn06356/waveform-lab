"""课程仓库：从 JSON 文件加载、校验、切换和保存课程。

应用本身只实现通用的实验流程引擎（步骤类型、测量判定、Atlas 仪器采集、
Tron 批改等）；具体课程内容（步骤、题目、理论值、容差、字段、清单、报告
要求与助教知识库）完全由课程 JSON 提供，可在不修改代码的情况下替换。
"""

from __future__ import annotations

import copy
import ast
import json
import logging
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .operation_engine import ALLOWED_ATLAS_ACTIONS, ALLOWED_OPERATIONS, PARSE_TYPES, RESERVED_VARIABLE_NAMES

LOGGER = logging.getLogger(__name__)

SCHEMA_VERSION = 1
STEP_KINDS = {'intro', 'checklist', 'measure', 'report', 'done'}
SLUG_PATTERN = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}$')
STEP_ID_PATTERN = re.compile(r'^[a-z][a-z0-9_]{0,63}$')
ITEM_ID_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
INSTRUMENT_ROLE_PATTERN = re.compile(r'^[a-z][a-z0-9_]{0,31}$')
ACTION_ID_PATTERN = re.compile(r'^[a-z][a-z0-9_]{0,63}$')
VARIABLE_PATH_PATTERN = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$')
SAVE_VARIABLE_PATTERN = re.compile(r'^[A-Za-z_][A-Za-z0-9_]{0,47}$')


class CourseError(RuntimeError):
    """课程文件缺失、格式错误或不可用。"""


def builtin_course_dir() -> Path:
    """源码树中的课程目录：backend/courses。"""
    return Path(__file__).resolve().parents[2] / 'courses'


def _read_builtin_archive_courses() -> List[Tuple[str, str]]:
    """从 .pyz 归档读取内置课程（打包后源码目录不是真实文件系统时使用）。"""
    path = Path(__file__).resolve()
    parts = path.parts
    archive_path: Optional[Path] = None
    inside: Tuple[str, ...] = ()
    for index, part in enumerate(parts):
        if part.lower().endswith('.pyz'):
            archive_path = Path(*parts[: index + 1])
            inside = parts[index + 1 :]
            break
    if archive_path is None or not archive_path.is_file() or len(inside) < 3:
        return []
    backend_dir = '/'.join(inside[:-3]).strip('/')
    prefix = f'{backend_dir}/courses/' if backend_dir else 'courses/'
    entries: List[Tuple[str, str]] = []
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for name in sorted(archive.namelist()):
                normalized = name.replace('\\', '/')
                if not normalized.startswith(prefix):
                    continue
                relative = normalized[len(prefix) :]
                if '/' in relative or not relative.endswith('.json'):
                    continue
                text = archive.read(name).decode('utf-8')
                entries.append((f'{archive_path}!/{normalized}', text))
    except (OSError, UnicodeDecodeError, zipfile.BadZipFile) as exc:
        LOGGER.warning('读取内置课程归档失败：%s', exc)
        return []
    return entries


def custom_course_dir() -> Path:
    """用户导入课程的可写目录（位于平台应用数据目录下）。"""
    try:
        from uvapi import UV_APP

        runtime = getattr(UV_APP.config, 'runtime', None)
        base = getattr(runtime, 'platform_app_data', None)
        if base:
            return Path(base).resolve() / 'custom_courses'
    except Exception:  # noqa: BLE001 - 允许在无平台上下文的单元测试中使用
        pass
    return builtin_course_dir() / 'custom'


def _require_str(value: Any, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise CourseError(f'{label} 必须是非空字符串')
    return value.strip() if not allow_empty else value


def _require_dict(value: Any, label: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise CourseError(f'{label} 必须是对象')
    return value


def _require_list(value: Any, label: str, *, allow_empty: bool = False) -> List[Any]:
    if not isinstance(value, list) or (not allow_empty and not value):
        raise CourseError(f'{label} 必须是非空数组' if not allow_empty else f'{label} 必须是数组')
    return value


def _number(value: Any, label: str, *, default: Optional[float] = None) -> float:
    if value is None and default is not None:
        return float(default)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CourseError(f'{label} 必须是数字')
    return float(value)


def _normalize_field(item: Any, step_id: str, index: int) -> Dict[str, Any]:
    item = _require_dict(item, f'步骤 {step_id} 的 fields[{index}]')
    key = _require_str(item.get('key'), f'步骤 {step_id} fields[{index}].key')
    if not re.match(r'^[A-Za-z_][A-Za-z0-9_]{0,47}$', key):
        raise CourseError(f'步骤 {step_id} 的字段 key 不合法：{key}')
    field: Dict[str, Any] = {
        'key': key,
        'label': str(item.get('label') or key),
        'unit': str(item.get('unit') or ''),
        'digits': int(item.get('digits', 2)),
        'required': bool(item.get('required', True)),
        'computed': False,
    }
    if 'min_exclusive' in item and item['min_exclusive'] is not None:
        field['min_exclusive'] = _number(item['min_exclusive'], f'步骤 {step_id} 字段 {key} 的 min_exclusive')
    if 'help' in item:
        field['help'] = str(item['help'])
    return field


def _normalize_computed(item: Any, step_id: str, index: int) -> Dict[str, Any]:
    item = _require_dict(item, f'步骤 {step_id} 的 computed[{index}]')
    spec: Dict[str, Any] = {
        'key': _require_str(item.get('key'), f'步骤 {step_id} computed[{index}].key'),
        'label': str(item.get('label') or item.get('key') or ''),
        'expression': _require_str(item.get('expression'), f'步骤 {step_id} computed[{index}].expression'),
        'unit': str(item.get('unit') or ''),
        'digits': int(item.get('digits', 2)),
    }
    return spec


def _normalize_option(item: Any, step_id: str, index: int) -> Dict[str, Any]:
    if isinstance(item, str):
        item = {'value': item}
    item = _require_dict(item, f'步骤 {step_id} option_set.options[{index}]')
    value = _require_str(item.get('value'), f'步骤 {step_id} option_set.options[{index}].value')
    theory = _require_dict(item.get('theory'), f'步骤 {step_id} 选项 {value} 的 theory')
    cleaned: Dict[str, Any] = {}
    for key, val in theory.items():
        cleaned[str(key)] = _number(val, f'步骤 {step_id} 选项 {value} 的 theory.{key}')
    option: Dict[str, Any] = {
        'value': value,
        'label': str(item.get('label') or value),
        'theory': cleaned,
    }
    if item.get('description'):
        option['description'] = str(item['description'])
    return option


def _integer(value: Any, label: str, *, default: int, minimum: int, maximum: int) -> int:
    """把配置值规范化到整数区间。"""
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
        raise CourseError(f'{label} 必须是整数')
    number = int(value)
    if number < minimum or number > maximum:
        raise CourseError(f'{label} 必须在 {minimum}~{maximum} 之间')
    return number


def _variable_path(value: Any, label: str) -> str:
    """校验变量路径（如 vpp 或 scope.x）。"""
    path = _require_str(value, label)
    if not VARIABLE_PATH_PATTERN.match(path):
        raise CourseError(f'{label} 不是合法的变量路径：{path}')
    return path


def _save_variable(value: Any, label: str) -> str:
    """校验保存变量名并禁止覆盖执行器保留变量。"""
    name = _require_str(value, label)
    if not SAVE_VARIABLE_PATTERN.match(name) or name in RESERVED_VARIABLE_NAMES:
        raise CourseError(f'{label} 不是合法的保存变量名：{name}')
    return name


def _scpi_commands(raw: Any, label: str) -> List[str]:
    """把单条命令或命令数组规范化为非空字符串数组。"""
    if isinstance(raw, str):
        raw = [raw]
    items = _require_list(raw, label)
    commands: List[str] = []
    for index, item in enumerate(items):
        command = _require_str(item, f'{label}[{index}]')
        commands.append(command)
    return commands


def _normalize_operation(item: Any, label: str) -> Dict[str, Any]:
    """校验并规范化一个通用操作（scpi.* / transform / atlas.action）。"""
    op = _require_dict(item, label)
    op_type = _require_str(op.get('op'), f'{label}.op')
    if op_type not in ALLOWED_OPERATIONS:
        raise CourseError(f'{label}.op 不受支持：{op_type}（允许：{", ".join(sorted(ALLOWED_OPERATIONS))}）')
    timeout_ms = _integer(op.get('timeout_ms'), f'{label}.timeout_ms', default=5000, minimum=100, maximum=120000)
    if op_type in {'scpi.write', 'scpi.batch', 'scpi.query'}:
        target = _require_str(op.get('target'), f'{label}.target')
        commands_raw = op.get('commands') if op.get('commands') is not None else op.get('command')
        commands = _scpi_commands(commands_raw, f'{label}.commands')
        required = bool(op.get('required', True))
        if op_type == 'scpi.write':
            return {
                'op': op_type,
                'target': target,
                'commands': commands,
                'required': required,
                'timeout_ms': timeout_ms,
            }
        if op_type == 'scpi.batch':
            return {
                'op': op_type,
                'target': target,
                'commands': commands,
                'required': required,
                'timeout_ms': timeout_ms,
            }
        save = _save_variable(op.get('save'), f'{label}.save')
        parse_type = str(op.get('parse') or 'number')
        if parse_type not in PARSE_TYPES:
            raise CourseError(f'{label}.parse 必须是 {"、".join(sorted(PARSE_TYPES))}')
        pattern = op.get('pattern')
        if pattern is not None:
            try:
                re.compile(str(pattern))
            except re.error as exc:
                raise CourseError(f'{label}.pattern 不是合法正则表达式：{exc}') from exc
        normalized: Dict[str, Any] = {
            'op': op_type,
            'target': target,
            'commands': commands,
            'save': save,
            'parse': parse_type,
            'scale': _number(op.get('scale'), f'{label}.scale', default=1.0),
            'required': required,
            'skip_zero': bool(op.get('skip_zero', True)),
            'timeout_ms': timeout_ms,
        }
        if pattern is not None:
            normalized['pattern'] = str(pattern)
        if op.get('label'):
            normalized['label'] = str(op['label'])
        return normalized
    if op_type == 'transform':
        expression = _require_str(op.get('expression'), f'{label}.expression')
        try:
            ast.parse(expression, mode='eval')
        except SyntaxError as exc:
            raise CourseError(f'{label}.expression 语法无效：{exc}') from exc
        return {
            'op': op_type,
            'expression': expression,
            'save': _save_variable(op.get('save'), f'{label}.save'),
        }
    action = _require_str(op.get('action'), f'{label}.action')
    if action not in ALLOWED_ATLAS_ACTIONS:
        raise CourseError(f'{label}.action 不在允许的 Atlas Action 白名单中：{action}')
    target = str(op.get('target') or '')
    args = op.get('args')
    if args is not None:
        args = _require_dict(args, f'{label}.args')
    timeout_s = _number(op.get('timeout_s'), f'{label}.timeout_s', default=15.0)
    if timeout_s <= 0 or timeout_s > 300:
        raise CourseError(f'{label}.timeout_s 必须在 0~300 秒之间')
    save = str(op.get('save') or '')
    if save:
        save = _save_variable(save, f'{label}.save')
    normalized_action: Dict[str, Any] = {
        'op': op_type,
        'action': action,
        'required': bool(op.get('required', True)),
        'timeout_s': timeout_s,
    }
    if target:
        normalized_action['target'] = target
    if args is not None:
        normalized_action['args'] = copy.deepcopy(args)
    if save:
        normalized_action['save'] = save
    return normalized_action


def _normalize_operations(raw: Any, label: str) -> List[Dict[str, Any]]:
    """校验并规范化一个非空操作数组。"""
    return [_normalize_operation(item, f'{label}[{index}]') for index, item in enumerate(_require_list(raw, label))]


def _normalize_plans(raw: Any, step_id: str) -> List[Dict[str, Any]]:
    """校验并规范化测量方案数组（每个方案带可选仪器数量条件和操作序列）。"""
    plans: List[Dict[str, Any]] = []
    for index, item in enumerate(_require_list(raw, f'步骤 {step_id} 的 plans')):
        plan = _require_dict(item, f'步骤 {step_id} plans[{index}]')
        name = str(plan.get('name') or f'plan_{index + 1}')
        when_raw = plan.get('when') or {}
        when = _require_dict(when_raw, f'步骤 {step_id} plans[{index}].when')
        minimums_raw = when.get('min_instruments') or {}
        minimums = _require_dict(minimums_raw, f'步骤 {step_id} plans[{index}].when.min_instruments')
        min_instruments: Dict[str, int] = {}
        for instrument_type, count in minimums.items():
            instrument_key = _require_str(instrument_type, f'步骤 {step_id} plans[{index}].when.min_instruments 键')
            min_instruments[instrument_key] = _integer(
                count,
                f'步骤 {step_id} plans[{index}].when.min_instruments.{instrument_key}',
                default=1,
                minimum=1,
                maximum=100,
            )
        plans.append(
            {
                'name': name,
                'when': {'min_instruments': min_instruments},
                'operations': _normalize_operations(
                    plan.get('operations'), f'步骤 {step_id} plans[{index}].operations'
                ),
            }
        )
    return plans


def _normalize_outputs(raw: Any, step_id: str, field_keys: set[str], computed_keys: set[str]) -> Dict[str, str]:
    """校验测量字段到变量路径的输出映射。"""
    if raw is None:
        return {}
    raw = _require_dict(raw, f'步骤 {step_id} 的 outputs')
    outputs: Dict[str, str] = {}
    for field_key, variable_path in raw.items():
        key = str(field_key)
        if key not in field_keys:
            raise CourseError(f'步骤 {step_id} 的 outputs.{key} 未在 fields 中定义')
        if key in computed_keys:
            raise CourseError(f'步骤 {step_id} 的 outputs.{key} 是计算字段，不能由仪器直接映射')
        outputs[key] = _variable_path(variable_path, f'步骤 {step_id} outputs.{key}')
    return outputs


def _normalize_waveform_outputs(raw: Any, step_id: str) -> List[Dict[str, Any]]:
    """校验真实波形输出配置。"""
    if raw is None:
        return []
    specs: List[Dict[str, Any]] = []
    for index, item in enumerate(_require_list(raw, f'步骤 {step_id} 的 waveform_outputs', allow_empty=True)):
        spec = _require_dict(item, f'步骤 {step_id} waveform_outputs[{index}]')
        entry: Dict[str, Any] = {
            'label': str(spec.get('label') or ''),
            'data': _variable_path(spec.get('data'), f'步骤 {step_id} waveform_outputs[{index}].data'),
            'x0': _waveform_axis_value(spec.get('x0', 0.0), f'步骤 {step_id} waveform_outputs[{index}].x0'),
            'dx': _waveform_axis_value(spec.get('dx', 1.0), f'步骤 {step_id} waveform_outputs[{index}].dx'),
            'x_unit': str(spec.get('x_unit') or 'ms'),
            'x_scale': _number(
                spec.get('x_scale'), f'步骤 {step_id} waveform_outputs[{index}].x_scale', default=1.0
            ),
            'max_points': _integer(
                spec.get('max_points'),
                f'步骤 {step_id} waveform_outputs[{index}].max_points',
                default=200,
                minimum=2,
                maximum=5000,
            ),
        }
        specs.append(entry)
    return specs


def _waveform_axis_value(value: Any, label: str) -> Any:
    """波形坐标起点/步长可以是数字或变量路径。"""
    if isinstance(value, str):
        return _variable_path(value, label)
    return _number(value, label)


def _normalize_instruments(raw: Any) -> Dict[str, Dict[str, Any]]:
    """校验课程声明的仪器角色。"""
    if raw is None:
        return {}
    raw = _require_dict(raw, 'instruments')
    roles: Dict[str, Dict[str, Any]] = {}
    for role, config in raw.items():
        role_name = str(role)
        if not INSTRUMENT_ROLE_PATTERN.match(role_name):
            raise CourseError(f'仪器角色名不合法：{role_name}')
        config = _require_dict(config, f'instruments.{role_name}')
        instrument_type = _require_str(config.get('instrument_type'), f'instruments.{role_name}.instrument_type')
        if not re.match(r'^[A-Za-z][A-Za-z0-9_]{0,63}$', instrument_type):
            raise CourseError(f'instruments.{role_name}.instrument_type 不合法：{instrument_type}')
        roles[role_name] = {
            'label': str(config.get('label') or role_name),
            'instrument_type': instrument_type,
            'index': _integer(config.get('index'), f'instruments.{role_name}.index', default=0, minimum=0, maximum=100),
            'required': bool(config.get('required', True)),
            'session': bool(config.get('session', True)),
        }
    return roles


def _normalize_actions(raw: Any) -> Dict[str, Dict[str, Any]]:
    """校验课程声明的命名操作。"""
    if raw is None:
        return {}
    raw = _require_dict(raw, 'actions')
    actions: Dict[str, Dict[str, Any]] = {}
    for action_id, config in raw.items():
        action_name = str(action_id)
        if not ACTION_ID_PATTERN.match(action_name):
            raise CourseError(f'action id 不合法：{action_name}')
        config = _require_dict(config, f'actions.{action_name}')
        actions[action_name] = {
            'label': str(config.get('label') or action_name),
            'description': str(config.get('description') or ''),
            'confirm': bool(config.get('confirm', False)),
            'operations': _normalize_operations(config.get('operations'), f'actions.{action_name}.operations'),
        }
    return actions


def _normalize_waveform(raw: Any, step_id: str) -> Dict[str, Any]:
    wf = _require_dict(raw, f'步骤 {step_id} 的 waveform')
    channels = []
    for i, item in enumerate(_require_list(wf.get('channels'), f'步骤 {step_id} waveform.channels')):
        if isinstance(item, str):
            label = item.strip() or f'CH{i + 1}'
        else:
            item = _require_dict(item, f'步骤 {step_id} waveform.channels[{i}]')
            label = str(item.get('label') or f'CH{i + 1}')
        channels.append({'label': label})
    return {
        'title': str(wf.get('title') or '示波器波形'),
        'description': str(wf.get('description') or ''),
        'channels': channels,
        'xy': bool(wf.get('xy', False)),
    }


def _normalize_step(raw: Any, index: int) -> Dict[str, Any]:
    step = _require_dict(raw, f'steps[{index}]')
    step_id = _require_str(step.get('id'), f'steps[{index}].id')
    if not STEP_ID_PATTERN.match(step_id):
        raise CourseError(f'步骤 id 不合法：{step_id}')
    kind = _require_str(step.get('kind'), f'步骤 {step_id} 的 kind')
    if kind not in STEP_KINDS:
        raise CourseError(f'步骤 {step_id} 的 kind 不受支持：{kind}')
    normalized: Dict[str, Any] = {
        'id': step_id,
        'kind': kind,
        'title': _require_str(step.get('title'), f'步骤 {step_id} 的 title'),
        'short': str(step.get('short') or step.get('title') or step_id),
        'group': str(step.get('group') or '实验流程'),
        'description': str(step.get('description') or ''),
    }
    if kind == 'intro':
        normalized['microcourse'] = bool(step.get('microcourse', True))
        normalized['quiz'] = bool(step.get('quiz', True))
        return normalized
    if kind == 'checklist':
        normalized['layout'] = str(step.get('layout') or 'list')
        if normalized['layout'] not in {'list', 'equipment', 'wire'}:
            raise CourseError(f'步骤 {step_id} 的 layout 必须是 list/equipment/wire')
        if step.get('diagram'):
            normalized['diagram'] = str(step['diagram'])
        if step.get('check_title'):
            normalized['check_title'] = str(step['check_title'])
        if step.get('check_description'):
            normalized['check_description'] = str(step['check_description'])
        if step.get('callout'):
            normalized['callout'] = str(step['callout'])
        if step.get('next_label'):
            normalized['next_label'] = str(step['next_label'])
        items = _require_list(step.get('items'), f'步骤 {step_id} 的 items')
        normalized_items = []
        seen: set[str] = set()
        for i, item in enumerate(items):
            item = _require_dict(item, f'步骤 {step_id} 的 items[{i}]')
            item_id = _require_str(item.get('id'), f'步骤 {step_id} items[{i}].id')
            if not ITEM_ID_PATTERN.match(item_id):
                raise CourseError(f'步骤 {step_id} 的检查项 id 不合法：{item_id}')
            if item_id in seen:
                raise CourseError(f'步骤 {step_id} 存在重复检查项 id：{item_id}')
            seen.add(item_id)
            entry = {
                'id': item_id,
                'label': _require_str(item.get('label'), f'步骤 {step_id} items[{i}].label'),
                'description': str(item.get('description') or ''),
                'required': bool(item.get('required', True)),
            }
            if item.get('icon'):
                entry['icon'] = str(item['icon'])
            normalized_items.append(entry)
        normalized['items'] = normalized_items
        return normalized
    if kind == 'report':
        return normalized
    if kind == 'done':
        return normalized
    # measure
    measurement = _require_dict(step.get('measurement'), f'步骤 {step_id} 的 measurement')
    fields_raw = _require_list(measurement.get('fields'), f'步骤 {step_id} measurement.fields')
    fields = [_normalize_field(item, step_id, i) for i, item in enumerate(fields_raw)]
    field_by_key = {f['key']: f for f in fields}
    if len(field_by_key) != len(fields):
        raise CourseError(f'步骤 {step_id} 存在重复测量字段 key')
    computed = [
        _normalize_computed(item, step_id, i)
        for i, item in enumerate(_require_list(measurement.get('computed', []), f'步骤 {step_id} measurement.computed', allow_empty=True))
    ]
    for spec in computed:
        if not re.match(r'^[A-Za-z_][A-Za-z0-9_]{0,47}$', spec['key']):
            raise CourseError(f'步骤 {step_id} 的计算字段 key 不合法：{spec["key"]}')
        if spec['key'] not in field_by_key:
            field = {
                'key': spec['key'],
                'label': spec['label'] or spec['key'],
                'unit': spec['unit'],
                'digits': spec['digits'],
                'required': True,
                'computed': True,
            }
            fields.append(field)
            field_by_key[spec['key']] = field
        else:
            field_by_key[spec['key']]['computed'] = True
            if spec['label']:
                field_by_key[spec['key']]['label'] = spec['label']
    theory = measurement.get('theory')
    if theory is not None:
        theory = _require_dict(theory, f'步骤 {step_id} 的 measurement.theory')
        theory = {str(k): _number(v, f'步骤 {step_id} theory.{k}') for k, v in theory.items()}
    option_set_raw = measurement.get('option_set')
    option_set = None
    options: List[Dict[str, Any]] = []
    if option_set_raw is not None:
        option_set_raw = _require_dict(option_set_raw, f'步骤 {step_id} 的 measurement.option_set')
        option_raw = _require_list(option_set_raw.get('options'), f'步骤 {step_id} option_set.options')
        options = [_normalize_option(item, step_id, i) for i, item in enumerate(option_raw)]
        seen_values: set[str] = set()
        for opt in options:
            if opt['value'] in seen_values:
                raise CourseError(f'步骤 {step_id} 存在重复选项：{opt["value"]}')
            seen_values.add(opt['value'])
            for f in fields:
                if f['key'] not in opt['theory']:
                    raise CourseError(f'步骤 {step_id} 选项 {opt["value"]} 的 theory 缺少字段 {f["key"]}')
        option_set = {
            'key': str(option_set_raw.get('key') or 'option'),
            'label': str(option_set_raw.get('label') or '选项'),
            'options': options,
            'require_all': bool(option_set_raw.get('require_all', False)),
            'default': str(option_set_raw.get('default') or 'first'),
            'inherit_from': str(option_set_raw.get('inherit_from') or ''),
        }
        if option_set['default'] not in {'first', 'first_unpassed', 'inherit'}:
            raise CourseError(f'步骤 {step_id} option_set.default 必须是 first/first_unpassed/inherit')
    else:
        if theory is None:
            raise CourseError(f'步骤 {step_id} 的 measurement 需要 theory 或 option_set')
        for f in fields:
            if f['key'] not in theory:
                raise CourseError(f'步骤 {step_id} 的 theory 缺少字段 {f["key"]}')
    if measurement.get('real') is not None:
        raise CourseError(
            f'步骤 {step_id} 的 real 配置已废弃，请改用 outputs、waveform_outputs 与 operations/plans 描述仪器采集'
        )
    computed_keys = {spec['key'] for spec in computed}
    outputs = _normalize_outputs(measurement.get('outputs'), step_id, set(field_by_key), computed_keys)
    waveform = measurement.get('waveform')
    normalized_waveform = _normalize_waveform(waveform, step_id) if waveform is not None else None
    waveform_outputs = _normalize_waveform_outputs(measurement.get('waveform_outputs'), step_id)
    if waveform_outputs and normalized_waveform is None:
        raise CourseError(f'步骤 {step_id} 配置了 waveform_outputs，但缺少 waveform 配置')
    plans_raw = measurement.get('plans')
    operations_raw = measurement.get('operations')
    if plans_raw is not None and operations_raw is not None:
        raise CourseError(f'步骤 {step_id} 不能同时配置 plans 与 operations')
    if plans_raw is not None:
        plans = _normalize_plans(plans_raw, step_id)
    elif operations_raw is not None:
        plans = [
            {
                'name': 'default',
                'when': {'min_instruments': {}},
                'operations': _normalize_operations(operations_raw, f'步骤 {step_id} operations'),
            }
        ]
    else:
        plans = []
    required_components = measurement.get('required_components') or {}
    required_components = _require_dict(required_components, f'步骤 {step_id} 的 required_components')
    manual_checks = []
    seen_manual: set[str] = set()
    for i, item in enumerate(_require_list(measurement.get('manual_checks', []), f'步骤 {step_id} manual_checks', allow_empty=True)):
        item = _require_dict(item, f'步骤 {step_id} manual_checks[{i}]')
        item_id = _require_str(item.get('id'), f'步骤 {step_id} manual_checks[{i}].id')
        if not ITEM_ID_PATTERN.match(item_id):
            raise CourseError(f'步骤 {step_id} 的操作确认项 id 不合法：{item_id}')
        if item_id in seen_manual:
            raise CourseError(f'步骤 {step_id} 存在重复操作确认项 id：{item_id}')
        seen_manual.add(item_id)
        entry = {
            'id': item_id,
            'label': _require_str(item.get('label'), f'步骤 {step_id} manual_checks[{i}].label'),
            'description': str(item.get('description') or ''),
            'required': bool(item.get('required', True)),
        }
        if item.get('icon'):
            entry['icon'] = str(item['icon'])
        manual_checks.append(entry)
    replace = measurement.get('replace_component')
    normalized_replace = None
    if replace is not None:
        replace = _require_dict(replace, f'步骤 {step_id} 的 replace_component')
        normalized_replace = {
            'key': _require_str(replace.get('key'), f'步骤 {step_id} replace_component.key'),
            'target': _require_str(replace.get('target'), f'步骤 {step_id} replace_component.target'),
            'label': str(replace.get('label') or replace.get('key') or '器件'),
            'title': str(replace.get('title') or '更换器件'),
            'instruction': str(replace.get('instruction') or ''),
            'power_off_required': bool(replace.get('power_off_required', True)),
            'checkbox_label': str(replace.get('checkbox_label') or '已关闭电源并完成更换'),
            'button_label': str(replace.get('button_label') or '确认已更换'),
            'check_item': str(replace.get('check_item') or ''),
        }
        if normalized_replace['check_item'] and normalized_replace['check_item'] not in seen_manual:
            raise CourseError(
                f'步骤 {step_id} replace_component.check_item 指向不存在的 manual_checks 项：{normalized_replace["check_item"]}'
            )
    normalized_measurement: Dict[str, Any] = {
        'fields': fields,
        'computed': computed,
        'theory': theory,
        'option_set': option_set,
        'plans': plans,
        'outputs': outputs,
        'waveform_outputs': waveform_outputs,
        'waveform': normalized_waveform,
        'power_required': bool(measurement.get('power_required', False)),
        'skip_tolerance': bool(measurement.get('skip_tolerance', False)),
        'required_components': {str(k): str(v) for k, v in required_components.items()},
        'replace_component': normalized_replace,
        'manual_checks': manual_checks,
        'guide': str(measurement.get('guide') or ''),
        'setup_hint': str(measurement.get('setup_hint') or ''),
        'theory_extras': [],
        'measure_title': str(measurement.get('measure_title') or '测量与记录'),
    }
    extras = measurement.get('theory_extras') or []
    for i, extra in enumerate(_require_list(extras, f'步骤 {step_id} theory_extras', allow_empty=True)):
        extra = _require_dict(extra, f'步骤 {step_id} theory_extras[{i}]')
        entry: Dict[str, Any] = {
            'label': _require_str(extra.get('label'), f'步骤 {step_id} theory_extras[{i}].label'),
            'unit': str(extra.get('unit') or ''),
        }
        if 'value' in extra:
            entry['value'] = _number(extra['value'], f'步骤 {step_id} theory_extras[{i}].value')
        if 'field' in extra:
            entry['field'] = str(extra['field'])
        if 'option' in extra:
            entry['option'] = str(extra['option'])
        if 'digits' in extra:
            entry['digits'] = int(extra['digits'])
        normalized_measurement['theory_extras'].append(entry)
    normalized['measurement'] = normalized_measurement
    return normalized


def _normalize_quiz(raw: Any) -> Dict[str, Any]:
    quiz = _require_dict(raw, 'quiz')
    pass_percent = _number(quiz.get('pass_percent'), 'quiz.pass_percent', default=80.0)
    if not 0 < pass_percent <= 100:
        raise CourseError('quiz.pass_percent 必须在 0~100 之间')
    questions_raw = _require_list(quiz.get('questions'), 'quiz.questions')
    questions = []
    seen: set[str] = set()
    for i, q in enumerate(questions_raw):
        q = _require_dict(q, f'quiz.questions[{i}]')
        qid = _require_str(q.get('id'), f'quiz.questions[{i}].id')
        if qid in seen:
            raise CourseError(f'预习题 id 重复：{qid}')
        seen.add(qid)
        options = _require_list(q.get('options'), f'预习题 {qid} 的 options')
        if len(options) < 2:
            raise CourseError(f'预习题 {qid} 至少需要 2 个选项')
        options = [str(o) for o in options]
        answer = q.get('answer')
        if isinstance(answer, bool) or not isinstance(answer, int) or not 0 <= answer < len(options):
            raise CourseError(f'预习题 {qid} 的 answer 必须是有效选项下标')
        questions.append({
            'id': qid,
            'topic': str(q.get('topic') or ''),
            'question': _require_str(q.get('question'), f'预习题 {qid} 的 question'),
            'options': options,
            'answer': answer,
            'explanation': str(q.get('explanation') or ''),
            'knowledge': str(q.get('knowledge') or ''),
        })
    return {'pass_percent': pass_percent, 'questions': questions}


def _normalize_microcourse(raw: Any) -> Dict[str, Any]:
    micro = _require_dict(raw, 'microcourse')
    chapters = _require_list(micro.get('chapters'), 'microcourse.chapters')
    cleaned_chapters = []
    for i, ch in enumerate(chapters):
        ch = _require_dict(ch, f'microcourse.chapters[{i}]')
        cleaned_chapters.append({
            'title': _require_str(ch.get('title'), f'microcourse.chapters[{i}].title'),
            'content': _require_str(ch.get('content'), f'microcourse.chapters[{i}].content'),
        })
    return {
        'title': _require_str(micro.get('title'), 'microcourse.title'),
        'summary': str(micro.get('summary') or ''),
        'duration_seconds': _number(micro.get('duration_seconds'), 'microcourse.duration_seconds', default=180.0),
        'chapters': cleaned_chapters,
    }


def _normalize_theory(raw: Any) -> Dict[str, Any]:
    theory = _require_dict(raw, 'theory')
    tolerance = _number(theory.get('tolerance_percent'), 'theory.tolerance_percent', default=10.0)
    if tolerance < 0:
        raise CourseError('theory.tolerance_percent 不能为负数')
    constants = []
    for i, item in enumerate(_require_list(theory.get('constants', []), 'theory.constants', allow_empty=True)):
        item = _require_dict(item, f'theory.constants[{i}]')
        key = _require_str(item.get('key'), f'theory.constants[{i}].key')
        constants.append({
            'key': key,
            'label': str(item.get('label') or key),
            'value': item.get('value'),
            'unit': str(item.get('unit') or ''),
            'digits': int(item.get('digits', 2)),
        })
        if isinstance(item.get('value'), (int, float)) and not isinstance(item.get('value'), bool):
            constants[-1]['value'] = float(item['value'])
        elif item.get('value') is not None and not isinstance(item.get('value'), str):
            raise CourseError(f'theory.constants[{i}].value 必须是数字或字符串')
    formulas = []
    for i, item in enumerate(_require_list(theory.get('formulas', []), 'theory.formulas', allow_empty=True)):
        item = _require_dict(item, f'theory.formulas[{i}]')
        formulas.append({
            'id': str(item.get('id') or f'formula_{i + 1}'),
            'label': str(item.get('label') or ''),
            'expression': _require_str(item.get('expression'), f'theory.formulas[{i}].expression'),
            'note': str(item.get('note') or ''),
        })
    return {'tolerance_percent': tolerance, 'constants': constants, 'formulas': formulas}


def _compile_pattern(pattern: str, label: str, *, flags: int = 0) -> None:
    try:
        re.compile(pattern, flags)
    except re.error as exc:
        raise CourseError(f'{label} 正则表达式不合法：{exc}') from exc


def _normalize_report(raw: Any) -> Dict[str, Any]:
    report = _require_dict(raw, 'report')
    rubric_raw = _require_dict(report.get('rubric'), 'report.rubric')
    formulas = []
    for i, item in enumerate(_require_list(rubric_raw.get('formulas', []), 'report.rubric.formulas', allow_empty=True)):
        item = _require_dict(item, f'report.rubric.formulas[{i}]')
        label = str(item.get('label') or f'公式 {i + 1}')
        patterns = _require_list(item.get('patterns'), f'report.rubric.formulas[{i}].patterns')
        patterns = [str(p) for p in patterns]
        for p in patterns:
            _compile_pattern(p, f'report.rubric.formulas[{i}]')
        formulas.append({'label': label, 'patterns': patterns})
    terms = []
    for i, item in enumerate(_require_list(rubric_raw.get('required_terms', []), 'report.rubric.required_terms', allow_empty=True)):
        if isinstance(item, str):
            item = {'label': item, 'patterns': [item]}
        item = _require_dict(item, f'report.rubric.required_terms[{i}]')
        label = str(item.get('label') or item.get('patterns') or f'要求 {i + 1}')
        patterns = _require_list(item.get('patterns'), f'report.rubric.required_terms[{i}].patterns')
        patterns = [str(p) for p in patterns]
        for p in patterns:
            _compile_pattern(p, f'report.rubric.required_terms[{i}]')
        terms.append({'label': label, 'patterns': patterns})
    conclusion_pattern = rubric_raw.get('conclusion_pattern')
    if conclusion_pattern:
        conclusion_pattern = str(conclusion_pattern)
        _compile_pattern(conclusion_pattern, 'report.rubric.conclusion_pattern')
    comments = []
    for i, item in enumerate(_require_list(rubric_raw.get('comments', []), 'report.rubric.comments', allow_empty=True)):
        item = _require_dict(item, f'report.rubric.comments[{i}]')
        pattern = str(item.get('pattern') or '')
        if not pattern:
            raise CourseError(f'report.rubric.comments[{i}].pattern 不能为空')
        _compile_pattern(pattern, f'report.rubric.comments[{i}].pattern')
        comments.append({'pattern': pattern, 'text': str(item.get('text') or '')})
    unit_pattern = str(rubric_raw.get('unit_pattern') or r'\d+(?:\.\d+)?\s*(?:k?Hz|MHz|Hz|µs|μs|us|ms|s|mV|V|%)')
    _compile_pattern(unit_pattern, 'report.rubric.unit_pattern', flags=re.I)
    return {
        'title': str(report.get('title') or '实验报告'),
        'card_title': str(report.get('card_title') or report.get('title') or '实验报告'),
        'description': str(report.get('description') or ''),
        'toolbar_hint': str(report.get('toolbar_hint') or ''),
        'purpose': str(report.get('purpose') or ''),
        'principles': [str(p) for p in _require_list(report.get('principles', []), 'report.principles', allow_empty=True)],
        'conclusion_placeholder': str(
            report.get('conclusion_placeholder') or '结论：请在此补充实验结论（分析测量结果与理论值的关系）。'
        ),
        'rubric': {
            'formulas': formulas,
            'required_terms': terms,
            'conclusion_pattern': conclusion_pattern,
            'min_data_values': int(rubric_raw.get('min_data_values', 0)),
            'unit_pattern': unit_pattern,
            'min_length': int(rubric_raw.get('min_length', 0)),
            'comments': comments,
        },
    }


def _normalize_assistant(raw: Any) -> Dict[str, Any]:
    assistant = raw if isinstance(raw, dict) else {}
    knowledge = []
    for i, item in enumerate(_require_list(assistant.get('knowledge', []), 'assistant.knowledge', allow_empty=True)):
        item = _require_dict(item, f'assistant.knowledge[{i}]')
        keywords = _require_list(item.get('keywords'), f'assistant.knowledge[{i}].keywords')
        knowledge.append({
            'keywords': [str(k) for k in keywords],
            'answer': _require_str(item.get('answer'), f'assistant.knowledge[{i}].answer'),
        })
    return {
        'quick_prompts': [str(p) for p in _require_list(assistant.get('quick_prompts', []), 'assistant.quick_prompts', allow_empty=True)],
        'empty_text': str(assistant.get('empty_text') or '关于课程内容、仪器操作或报告写作，随时向 Tron 提问。'),
        'input_placeholder': str(assistant.get('input_placeholder') or '向 Tron 提问…（Enter 发送）'),
        'knowledge': knowledge,
        'default_answer': str(assistant.get('default_answer') or '请按照左侧步骤依次完成当前课程。当前状态：{state_brief}'),
    }


def _validate_operation_targets(
    steps: List[Dict[str, Any]],
    actions: Dict[str, Dict[str, Any]],
    instruments: Dict[str, Dict[str, Any]],
) -> None:
    """校验操作中引用的仪器角色均已在课程中声明。"""
    def check(operations: List[Dict[str, Any]], where: str) -> None:
        for index, operation in enumerate(operations):
            target = operation.get('target')
            if target and target not in instruments:
                raise CourseError(f'{where} 的第 {index + 1} 个操作引用了未定义的仪器角色：{target}')

    for step in steps:
        if step['kind'] != 'measure':
            continue
        for plan in step['measurement']['plans']:
            check(plan['operations'], f'步骤 {step["id"]} 的方案 {plan["name"]}')
    for action_id, action in actions.items():
        check(action['operations'], f'action {action_id}')


def validate_course(raw: Any) -> Dict[str, Any]:
    """校验并规范化一个课程对象；返回深拷贝后的课程字典。"""
    if not isinstance(raw, dict):
        raise CourseError('课程文件内容必须是 JSON 对象')
    course = copy.deepcopy(raw)
    if int(course.get('schema_version', 1)) != SCHEMA_VERSION:
        raise CourseError(f'不支持的课程 schema_version：{course.get("schema_version")}')
    course_id = _require_str(course.get('id'), 'id')
    if not SLUG_PATTERN.match(course_id):
        raise CourseError(f'课程 id 不合法：{course_id}（只允许小写字母、数字、下划线和连字符）')
    title = _require_str(course.get('title'), 'title')
    version = str(course.get('version') or '1.0.0')
    description = str(course.get('description') or '')
    subtitle = str(course.get('subtitle') or description)
    badge = str(course.get('badge') or title)
    theory = _normalize_theory(course.get('theory'))
    steps_raw = _require_list(course.get('steps'), 'steps')
    steps = [_normalize_step(step, i) for i, step in enumerate(steps_raw)]
    step_ids = [s['id'] for s in steps]
    if len(set(step_ids)) != len(step_ids):
        raise CourseError('步骤 id 必须唯一')
    kinds = [s['kind'] for s in steps]
    if kinds.count('done') != 1 or kinds[-1] != 'done':
        raise CourseError('steps 必须包含且仅包含一个位于最后的 done 步骤')
    if 'intro' in kinds and kinds.count('intro') > 1:
        raise CourseError('intro 步骤最多一个')
    if 'report' in kinds and kinds.count('report') > 1:
        raise CourseError('report 步骤最多一个')
    step_map = {s['id']: s for s in steps}
    for step in steps:
        if step['kind'] != 'measure':
            continue
        measurement = step['measurement']
        option_set = measurement.get('option_set')
        if option_set and option_set.get('inherit_from'):
            source = step_map.get(option_set['inherit_from'])
            if not source or source['kind'] != 'measure' or not source['measurement'].get('option_set'):
                raise CourseError(
                    f'步骤 {step["id"]} 的 option_set.inherit_from 指向不存在的可选值步骤：{option_set["inherit_from"]}'
                )
        if option_set and option_set.get('default') == 'first_unpassed' and not option_set.get('require_all'):
            option_set['require_all'] = True
    instruments = _normalize_instruments(course.get('instruments'))
    actions = _normalize_actions(course.get('actions'))
    _validate_operation_targets(steps, actions, instruments)
    step_keys = [s['kind'] for s in steps]
    if step_keys.count('intro') > 1:
        raise CourseError('intro 步骤最多一个')
    microcourse = None
    quiz = None
    if 'intro' in kinds:
        microcourse = _normalize_microcourse(course.get('microcourse'))
        quiz = _normalize_quiz(course.get('quiz'))
    report = None
    if 'report' in kinds:
        report = _normalize_report(course.get('report'))
    for step in steps:
        if step['kind'] == 'report' and report is None:
            raise CourseError('存在 report 步骤但缺少 report 配置')
    start_raw = course.get('start') if isinstance(course.get('start'), dict) else {}
    features = []
    for i, item in enumerate(_require_list(start_raw.get('features', []), 'start.features', allow_empty=True)):
        item = _require_dict(item, f'start.features[{i}]')
        features.append({
            'icon': str(item.get('icon') or '•'),
            'tone': str(item.get('tone') or 'blue'),
            'title': str(item.get('title') or ''),
            'text': str(item.get('text') or ''),
        })
    power_raw = course.get('power') if isinstance(course.get('power'), dict) else {}
    power = {
        'voltage': _number(power_raw.get('voltage'), 'power.voltage', default=12.0),
        'max_voltage': _number(power_raw.get('max_voltage'), 'power.max_voltage', default=24.0),
        'label': str(power_raw.get('label') or '实验电源'),
        'on_action': str(power_raw.get('on_action') or ''),
        'off_action': str(power_raw.get('off_action') or ''),
    }
    if power['voltage'] <= 0 or power['max_voltage'] <= 0 or power['voltage'] > power['max_voltage']:
        raise CourseError('power 配置不合法')
    for field in ('on_action', 'off_action'):
        action_id = power[field]
        if action_id and action_id not in actions:
            raise CourseError(f'power.{field} 引用了未定义的 action：{action_id}')
    diagnostics = [str(d) for d in _require_list(course.get('diagnostics', []), 'diagnostics', allow_empty=True)]
    assistant = _normalize_assistant(course.get('assistant'))
    normalized = {
        'schema_version': SCHEMA_VERSION,
        'id': course_id,
        'version': version,
        'title': title,
        'subtitle': subtitle,
        'badge': badge,
        'description': description,
        'start': {
            'eyebrow': str(start_raw.get('eyebrow') or badge),
            'title': str(start_raw.get('title') or title),
            'lead': str(start_raw.get('lead') or description),
            'features': features,
            'start_button': str(start_raw.get('start_button') or '开始实验'),
            'continue_button': str(start_raw.get('continue_button') or '继续实验'),
            'note': str(start_raw.get('note') or ''),
        },
        'theory': theory,
        'power': power,
        'instruments': instruments,
        'actions': actions,
        'steps': steps,
        'microcourse': microcourse,
        'quiz': quiz,
        'report': report,
        'diagnostics': diagnostics,
        'assistant': assistant,
    }
    return normalized


class CourseRepository:
    """课程仓库：扫描目录、校验加载、按 id 获取并提供导入保存能力。"""

    def __init__(
        self,
        directories: Optional[Iterable[Path]] = None,
        write_dir: Optional[Path] = None,
    ) -> None:
        """初始化仓库；不传目录时使用内置课程目录与平台数据目录下的自定义课程目录。"""
        if directories is None:
            directories = [builtin_course_dir(), custom_course_dir()]
            self._include_builtin_archive = True
        else:
            self._include_builtin_archive = False
        self._directories = [Path(d) for d in directories]
        self._write_dir = Path(write_dir) if write_dir is not None else (
            custom_course_dir() if directories is None else self._directories[-1]
        )
        self._courses: Dict[str, Dict[str, Any]] = {}
        self._sources: Dict[str, str] = {}
        self._errors: List[Dict[str, str]] = []
        self.reload()

    @property
    def directories(self) -> List[Path]:
        """仓库扫描的目录列表。"""
        return list(self._directories)

    def reload(self) -> None:
        """重新扫描全部课程目录；无效文件会被记录但不影响其他课程。"""
        loaded: Dict[str, Dict[str, Any]] = {}
        sources: Dict[str, str] = {}
        errors: List[Dict[str, str]] = []
        entries: List[Tuple[str, str]] = []
        for directory in self._directories:
            try:
                is_directory = directory.is_dir()
            except OSError:
                is_directory = False
            if not is_directory:
                continue
            for path in sorted(directory.glob('*.json')):
                try:
                    entries.append((str(path), path.read_text(encoding='utf-8')))
                except OSError as exc:
                    errors.append({'file': str(path), 'error': str(exc)})
                    LOGGER.warning('课程文件加载失败 %s：%s', path, exc)
        if self._include_builtin_archive:
            try:
                has_builtin_directory = builtin_course_dir().is_dir()
            except OSError:
                has_builtin_directory = False
            if not has_builtin_directory:
                entries = _read_builtin_archive_courses() + entries
        for label, text in entries:
            try:
                raw = json.loads(text)
                course = validate_course(raw)
            except Exception as exc:  # noqa: BLE001
                errors.append({'file': label, 'error': str(exc)})
                LOGGER.warning('课程文件加载失败 %s：%s', label, exc)
                continue
            if course['id'] in loaded and loaded[course['id']]['version'] != course['version']:
                LOGGER.info('课程 %s 被 %s 覆盖', course['id'], label)
            loaded[course['id']] = course
            sources[course['id']] = label
        if not loaded:
            detail = '；'.join(f'{e["file"]}: {e["error"]}' for e in errors[:3])
            raise CourseError('没有找到可用课程，请检查 backend/courses 目录。' + (f' {detail}' if detail else ''))
        self._courses = loaded
        self._sources = sources
        self._errors = errors

    def errors(self) -> List[Dict[str, str]]:
        """最近一次加载中跳过的无效课程文件。"""
        return list(self._errors)

    def list_summaries(self) -> List[Dict[str, Any]]:
        """返回课程摘要列表（用于选择器与列表展示）。"""
        summaries = []
        for course in self._courses.values():
            summaries.append({
                'id': course['id'],
                'title': course['title'],
                'subtitle': course['subtitle'],
                'version': course['version'],
                'description': course['description'],
                'step_count': len(course['steps']),
            })
        return summaries

    def default_course_id(self) -> str:
        """默认课程：若存在首选 id 则选它，否则使用第一个课程。"""
        if 'waveform-oscillator' in self._courses:
            return 'waveform-oscillator'
        return next(iter(self._courses))

    def course_ids(self) -> List[str]:
        """全部课程 id。"""
        return list(self._courses.keys())

    def get(self, course_id: str) -> Dict[str, Any]:
        """按 id 获取课程（深拷贝，避免调用方误改缓存）。"""
        course = self._courses.get(course_id)
        if course is None:
            raise CourseError(f'课程不存在：{course_id}')
        return copy.deepcopy(course)

    def source_path(self, course_id: str) -> Optional[str]:
        """课程来源文件路径。"""
        return self._sources.get(course_id)

    def save_course(self, raw: Any) -> Dict[str, Any]:
        """校验并保存导入的课程 JSON 到可写课程目录，然后重新加载仓库。"""
        course = validate_course(raw)
        directory = self._write_dir
        try:
            directory.mkdir(parents=True, exist_ok=True)
            target = directory / f'{course["id"]}.json'
            temp = target.with_name(target.name + '.tmp')
            temp.write_text(json.dumps(course, ensure_ascii=False, indent=2), encoding='utf-8')
            temp.replace(target)
        except OSError as exc:
            raise CourseError(f'课程保存失败（目录不可写）：{directory}：{exc}') from exc
        if directory not in self._directories:
            self._directories.append(directory)
        self.reload()
        return course
