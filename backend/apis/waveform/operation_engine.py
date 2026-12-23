"""课程驱动的通用仪器操作执行器。

执行器只认识少量与学科无关的操作原语：``scpi.write``、``scpi.query``、
``scpi.batch``、``transform`` 与 ``atlas.action``。具体仪器角色、命令模板、
结果变量和测量字段的映射全部写在课程 JSON 中；步骤不再包含示波器或万用表
专用分支。
"""

from __future__ import annotations

import ast
import copy
import logging
import math
import re
from typing import Any, Dict, List, Optional, Tuple

from .atlas_client import AtlasError, parse_number, parse_number_list

LOGGER = logging.getLogger(__name__)

ALLOWED_OPERATIONS = frozenset({'scpi.write', 'scpi.query', 'scpi.batch', 'transform', 'atlas.action'})
PARSE_TYPES = frozenset({'number', 'integer', 'string', 'text', 'number_list', 'boolean'})
RESERVED_VARIABLE_NAMES = frozenset(
    {'course', 'state', 'power', 'option', 'settings', 'theory', 'constants', 'step'}
)
# 只开放只读或连接检查类 Atlas Action，避免课程文件触发破坏性操作。
ALLOWED_ATLAS_ACTIONS = frozenset(
    {
        'instrument_tree_search',
        'insTree_summary_get',
        'instrument_search',
        'instrument_detail_get',
        'instrument_functions_grep',
        'instrument_test_connection',
        'scpi_commands_grep',
        'scpi_commands_search',
        'scpi_Favorites_get',
        'scpi_history_get',
        'gpib_resources_get',
        'ivi_resourcesList_get',
        'ivi_resources_get',
        'scpi_resources_get',
        'plugin_package_get_by_device',
        'plugin_package_get_by_resource',
        'get_app_config',
        'get_attribute',
        'get_all_action_details',
    }
)
_ALLOWED_FUNCS: Dict[str, Any] = {
    'abs': abs,
    'min': min,
    'max': max,
    'round': round,
    'sqrt': math.sqrt,
    'pow': pow,
}
_TEMPLATE_PATTERN = re.compile(r'\{([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)(?::([^{}]+))?\}')
_IDENTIFIER_PATTERN = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


class OperationError(RuntimeError):
    """通用仪器操作执行失败（消息直接展示给用户）。"""


def _eval_numeric(expression: str, variables: Dict[str, float]) -> float:
    """安全求值 transform 表达式（只允许数值、四则运算与少量数学函数）。"""
    try:
        tree = ast.parse(expression, mode='eval')
    except SyntaxError as exc:
        raise OperationError(f'计算表达式无效：{expression}') from exc
    env: Dict[str, Any] = {'pi': math.pi, 'e': math.e}
    env.update(
        {
            key: float(value)
            for key, value in variables.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }
    )

    def walk(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in env:
                raise OperationError(f'计算表达式引用了未知变量：{node.id}')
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
                    raise OperationError('计算表达式时出现除数为零。')
                return left / right
            if isinstance(node.op, ast.Pow):
                return left**right
            raise OperationError(f'计算表达式使用了不支持的运算符：{expression}')
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _ALLOWED_FUNCS:
            if node.keywords:
                raise OperationError(f'计算表达式不支持关键字参数：{expression}')
            args = [walk(arg) for arg in node.args]
            try:
                return float(_ALLOWED_FUNCS[node.func.id](*args))
            except Exception as exc:  # noqa: BLE001 - 把底层数学错误转换为用户可读消息
                raise OperationError(f'计算表达式执行失败：{exc}') from exc
        raise OperationError(f'计算表达式包含不支持的语法：{expression}')

    value = walk(tree)
    if not math.isfinite(value):
        raise OperationError(f'计算结果不是有限数值：{expression}')
    return float(value)


def _as_number(value: Any, label: str) -> float:
    """把变量值转换为有限浮点数，否则抛出 OperationError。"""
    if isinstance(value, bool) or value is None:
        raise OperationError(f'{label} 必须是数值：{value!r}')
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise OperationError(f'{label} 必须是数值：{value!r}') from exc
    if not math.isfinite(number):
        raise OperationError(f'{label} 必须是有限数值：{value!r}')
    return number


def _parse_boolean(raw: str) -> bool:
    """解析常见的仪器布尔返回文本。"""
    text = raw.strip().upper()
    if text in {'1', 'ON', 'TRUE', 'YES'}:
        return True
    if text in {'0', 'OFF', 'FALSE', 'NO'}:
        return False
    raise OperationError(f'无法解析布尔值：{raw!r}')


class OperationExecutor:
    """执行课程中声明的操作序列，并管理 Atlas 仪器会话与变量。"""

    def __init__(self, atlas: Any, course: Dict[str, Any], variables: Optional[Dict[str, Any]] = None) -> None:
        """保存 Atlas 客户端、课程定义与初始变量；仪器发现与会话均延迟到使用时。"""
        self.atlas = atlas
        self.roles: Dict[str, Any] = course.get('instruments') or {}
        self.variables: Dict[str, Any] = dict(variables or {})
        self._type_cache: Dict[str, List[Dict[str, Any]]] = {}
        self._sessions: List[str] = []
        self._labels: List[str] = []
        self._command_notes: List[str] = []
        self._waveform_error = ''
        self.warnings: List[str] = []

    # ------------------------------------------------------------------
    # 会话与变量
    # ------------------------------------------------------------------
    def __enter__(self) -> 'OperationExecutor':
        """支持 with 语法执行操作。"""
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        """退出 with 时释放 Atlas 会话。"""
        self.close()

    def close(self) -> None:
        """释放所有由本执行器申请的 Atlas 会话（幂等）。"""
        sessions, self._sessions = list(self._sessions), []
        for key in reversed(sessions):
            try:
                self.atlas.release_session(key)
            except Exception as exc:  # noqa: BLE001 - 释放失败只记录，不影响主流程
                LOGGER.warning('释放仪器会话失败 %s: %s', key, exc)

    @property
    def instrument_label(self) -> str:
        """已访问仪器的显示名称。"""
        return '、'.join(self._labels)

    @property
    def command_notes(self) -> List[str]:
        """已成功执行的查询命令说明。"""
        return list(self._command_notes)

    def _lookup_path(self, path: str) -> Any:
        """按点分路径读取变量（例如 power.voltage）。"""
        current: Any = self.variables
        for part in path.split('.'):
            if not isinstance(current, dict) or part not in current:
                raise OperationError(f'变量不存在：{path}')
            current = current[part]
        return current

    def _render_template(self, text: str) -> str:
        """渲染命令/参数模板中的 {path} 与 {path:spec} 占位符。"""

        def replace(match: re.Match[str]) -> str:
            path = match.group(1)
            spec = match.group(2)
            value = self._lookup_path(path)
            if spec:
                try:
                    return format(value, spec)
                except (ValueError, TypeError) as exc:
                    raise OperationError(f'无法格式化模板变量 {{{path}:{spec}}}：{exc}') from exc
            if isinstance(value, bool):
                return 'ON' if value else 'OFF'
            if isinstance(value, float):
                return format(value, '.12g')
            return str(value)

        try:
            return _TEMPLATE_PATTERN.sub(replace, text)
        except KeyError as exc:
            raise OperationError(f'无法渲染命令模板：{text}') from exc

    def _flat_numbers(self) -> Dict[str, float]:
        """收集可用于 transform 表达式的扁平数值变量。"""
        result: Dict[str, float] = {}
        # 先收集核心上下文（常量/设置/理论/选项/电源/状态），再收集已保存的变量。
        for name in ('constants', 'settings', 'theory', 'option', 'power', 'state'):
            container = self.variables.get(name)
            if not isinstance(container, dict):
                continue
            for key, value in container.items():
                if _IDENTIFIER_PATTERN.match(key) and isinstance(value, (int, float)) and not isinstance(value, bool):
                    result[key] = float(value)
        for key, value in self.variables.items():
            if key in RESERVED_VARIABLE_NAMES:
                continue
            if _IDENTIFIER_PATTERN.match(key) and isinstance(value, (int, float)) and not isinstance(value, bool):
                result[key] = float(value)
        return result

    # ------------------------------------------------------------------
    # 仪器角色
    # ------------------------------------------------------------------
    def _find_instruments(self, instrument_type: str) -> List[Dict[str, Any]]:
        """按仪器类型查询 Atlas 并缓存本次执行结果。"""
        if instrument_type not in self._type_cache:
            try:
                instruments = self.atlas.find_instruments(instrument_type)
            except Exception as exc:  # noqa: BLE001 - Atlas 调用错误统一转换
                raise OperationError(f'查询 Atlas 仪器失败（{instrument_type}）：{exc}') from exc
            self._type_cache[instrument_type] = list(instruments or [])
        return self._type_cache[instrument_type]

    def count_instruments(self, instrument_type: str) -> int:
        """返回某类型已注册仪器数量，用于方案条件判断。"""
        return len(self._find_instruments(instrument_type))

    def _role_instrument(self, role: str) -> Optional[Dict[str, Any]]:
        """解析仪器角色，校验可用并申请会话（可选角色缺失时返回 None）。"""
        config = self.roles.get(role)
        if not isinstance(config, dict):
            raise OperationError(f'课程未定义仪器角色：{role}')
        instrument_type = str(config.get('instrument_type') or config.get('type') or '')
        if not instrument_type:
            raise OperationError(f'仪器角色 {role} 缺少 instrument_type')
        instruments = self._find_instruments(instrument_type)
        index = int(config.get('index', 0) or 0)
        required = bool(config.get('required', True))
        if index < 0 or index >= len(instruments):
            if required:
                raise OperationError(
                    f'Atlas 中未找到已注册的 {instrument_type} 仪器（角色 {role}），请先在 Atlas 中完成仪器发现与连接。'
                )
            return None
        instrument = instruments[index]
        try:
            self.atlas.require_available(instrument)
            if bool(config.get('session', True)):
                key = str(instrument['key'])
                if key not in self._sessions:
                    self.atlas.request_session(key)
                    self._sessions.append(key)
        except AtlasError as exc:
            raise OperationError(str(exc)) from exc
        label = instrument.get('label') or instrument.get('model') or instrument.get('key') or role
        label = str(label)
        if label not in self._labels:
            self._labels.append(label)
        return instrument

    # ------------------------------------------------------------------
    # 操作原语
    # ------------------------------------------------------------------
    def execute_operations(self, operations: List[Dict[str, Any]]) -> None:
        """按顺序执行一组规范化操作。"""
        for index, operation in enumerate(operations or []):
            op = str(operation.get('op') or '')
            if op == 'scpi.write':
                self._op_scpi_write(operation)
            elif op == 'scpi.batch':
                self._op_scpi_batch(operation)
            elif op == 'scpi.query':
                self._op_scpi_query(operation)
            elif op == 'transform':
                self._op_transform(operation)
            elif op == 'atlas.action':
                self._op_atlas_action(operation)
            else:
                raise OperationError(f'不支持的操作类型（第 {index + 1} 项）：{op or "空"}')

    def _op_scpi_write(self, operation: Dict[str, Any]) -> None:
        """执行一条或多条写命令（配置步骤通常 required=false）。"""
        instrument = self._role_instrument(str(operation['target']))
        if instrument is None:
            return
        key = str(instrument['key'])
        timeout_ms = int(operation.get('timeout_ms', 5000) or 5000)
        required = bool(operation.get('required', True))
        for template in operation.get('commands') or []:
            command = self._render_template(str(template))
            try:
                result = self.atlas.scpi_execute(key, command, timeout_ms=timeout_ms)
            except Exception as exc:  # noqa: BLE001
                if required:
                    raise OperationError(f'仪器命令执行失败：{command} -> {exc}') from exc
                self.warnings.append(f'命令执行失败：{command} -> {exc}')
                LOGGER.warning('可选仪器命令失败 %s: %s', command, exc)
                continue
            if not result.get('success'):
                error = str(result.get('error') or 'SCPI 执行失败')
                if required:
                    raise OperationError(f'仪器命令失败：{command} -> {error}')
                self.warnings.append(f'命令失败：{command} -> {error}')
                LOGGER.warning('可选仪器命令失败 %s: %s', command, error)

    def _op_scpi_batch(self, operation: Dict[str, Any]) -> None:
        """批量执行写命令。"""
        instrument = self._role_instrument(str(operation['target']))
        if instrument is None:
            return
        key = str(instrument['key'])
        timeout_ms = int(operation.get('timeout_ms', 5000) or 5000)
        commands = [self._render_template(str(c)) for c in operation.get('commands') or []]
        try:
            result = self.atlas.scpi_batch(key, commands, timeout_ms=timeout_ms)
        except Exception as exc:  # noqa: BLE001
            raise OperationError(f'批量仪器命令执行失败：{exc}') from exc
        if not result.get('success') and bool(operation.get('required', True)):
            raise OperationError(f'批量仪器命令失败：{result.get("error") or "SCPI 执行失败"}')

    def _op_scpi_query(self, operation: Dict[str, Any]) -> None:
        """按备选命令顺序查询并解析变量（required=false 时分则忽略失败）。"""
        instrument = self._role_instrument(str(operation['target']))
        if instrument is None:
            return
        key = str(instrument['key'])
        timeout_ms = int(operation.get('timeout_ms', 5000) or 5000)
        required = bool(operation.get('required', True))
        skip_zero = bool(operation.get('skip_zero', True))
        parse_type = str(operation.get('parse') or 'number')
        scale = float(operation.get('scale', 1.0) or 1.0)
        save = str(operation.get('save') or '')
        pattern = str(operation.get('pattern') or '')
        label = str(operation.get('label') or save or '测量值')
        commands = list(operation.get('commands') or [])
        last_error = ''
        for index, template in enumerate(commands):
            command = self._render_template(str(template))
            try:
                result = self.atlas.scpi_execute(key, command, timeout_ms=timeout_ms)
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc)
                continue
            if not result.get('success'):
                last_error = str(result.get('error') or 'SCPI 执行失败')
                continue
            response = result.get('response')
            raw = '' if response is None else str(response)
            if pattern and not re.search(pattern, raw):
                last_error = f'返回值不匹配模式 {pattern}（{command}）'
                continue
            try:
                value = self._parse_response(raw, parse_type, scale)
            except (AtlasError, OperationError) as exc:
                last_error = str(exc)
                continue
            is_last = index == len(commands) - 1
            if skip_zero and not is_last and isinstance(value, (int, float)) and abs(float(value)) < 1e-15:
                last_error = f'读数为 0（{command}）'
                continue
            self.variables[save] = value
            self._command_notes.append(f'{save}={command}')
            return
        if required:
            raise OperationError(f'无法读取 {label}：{last_error or "无可用命令"}')
        self.warnings.append(f'可选查询失败（{label}）：{last_error or "无可用命令"}')
        LOGGER.warning('可选仪器查询失败 %s: %s', label, last_error)

    @staticmethod
    def _parse_response(raw: str, parse_type: str, scale: float) -> Any:
        """把仪器返回文本按配置类型解析为数值/字符串/列表/布尔。"""
        if parse_type in {'string', 'text'}:
            return raw.strip()
        if parse_type == 'boolean':
            return _parse_boolean(raw)
        if parse_type == 'number_list':
            values = parse_number_list(raw)
            if not values:
                raise OperationError('仪器返回空数组')
            return [float(value) * scale for value in values]
        value = parse_number(raw, 1.0)
        if parse_type == 'integer':
            return int(round(value * scale))
        return value * scale

    def _op_transform(self, operation: Dict[str, Any]) -> None:
        """计算受限数学表达式并保存到变量。"""
        save = str(operation.get('save') or '')
        expression = self._render_template(str(operation.get('expression') or ''))
        value = _eval_numeric(expression, self._flat_numbers())
        self.variables[save] = value

    def _op_atlas_action(self, operation: Dict[str, Any]) -> None:
        """调用白名单中的只读 Atlas Action，可自动注入目标仪器 device_key。"""
        action = str(operation.get('action') or '')
        if action not in ALLOWED_ATLAS_ACTIONS:
            raise OperationError(f'不允许的 Atlas Action：{action}')
        args = copy.deepcopy(operation.get('args') or {})
        role = str(operation.get('target') or '')
        if role:
            instrument = self._role_instrument(role)
            if instrument is None:
                return
            args['device_key'] = instrument['key']
        rendered: Dict[str, Any] = {}
        for key, value in args.items():
            rendered[key] = self._render_template(value) if isinstance(value, str) else value
        timeout = float(operation.get('timeout_s', 15.0) or 15.0)
        try:
            result = self.atlas.call_action(action, timeout=timeout, **rendered)
        except Exception as exc:  # noqa: BLE001
            raise OperationError(f'Atlas Action 调用失败（{action}）：{exc}') from exc
        save = str(operation.get('save') or '')
        if save:
            self.variables[save] = result
        self._command_notes.append(f'atlas.{action}')

    # ------------------------------------------------------------------
    # 测量与动作入口
    # ------------------------------------------------------------------
    @staticmethod
    def plan_matches(plan: Dict[str, Any], executor: 'OperationExecutor') -> bool:
        """判断方案的 when.min_instruments 条件是否满足。"""
        condition = plan.get('when') or {}
        minimums = condition.get('min_instruments') or {}
        for instrument_type, count in minimums.items():
            if executor.count_instruments(str(instrument_type)) < int(count):
                return False
        return True

    def acquire(self, measurement: Dict[str, Any]) -> Dict[str, Any]:
        """执行测量方案并组装原始读数、波形及说明。"""
        plans = list(measurement.get('plans') or [])
        if not plans:
            raise OperationError('课程未配置仪器操作（plans），无法通过 Atlas 读取数据。')
        selected: Optional[Dict[str, Any]] = None
        for plan in plans:
            if self.plan_matches(plan, self):
                selected = plan
                break
        if selected is None:
            raise OperationError('当前 Atlas 仪器配置不满足课程要求的测量方案，请检查仪器发现与连接状态。')
        self.execute_operations(selected.get('operations') or [])
        outputs = measurement.get('outputs') or {}
        raw_values: Dict[str, float] = {}
        for field_key, variable_path in outputs.items():
            try:
                value = self._lookup_path(str(variable_path))
            except OperationError:
                continue
            raw_values[str(field_key)] = _as_number(value, f'输出字段 {field_key}')
        waveform_error = ''
        waveforms: Optional[Dict[str, Any]] = None
        try:
            waveforms = self._build_waveforms(measurement)
        except OperationError as exc:
            waveform_error = str(exc)
            self.warnings.append(f'波形组装失败：{exc}')
            LOGGER.warning('波形组装失败：%s', exc)
        self._waveform_error = waveform_error
        return {
            'raw_values': raw_values,
            'waveforms': waveforms,
            'instrument_label': self.instrument_label or '真实仪器',
            'note': self._build_note(waveform_error),
            'commands': list(self._command_notes),
        }

    def run_action(self, action_config: Dict[str, Any]) -> Dict[str, Any]:
        """执行课程 actions 中定义的命名操作序列。"""
        self.execute_operations(action_config.get('operations') or [])
        return {
            'commands': list(self._command_notes),
            'instrument_label': self.instrument_label or '真实仪器',
            'note': self._build_note(''),
        }

    def _build_note(self, waveform_error: str) -> str:
        """生成读数附带的真实仪器说明。"""
        parts: List[str] = []
        if self._labels:
            parts.append('真实仪器：' + '、'.join(self._labels))
        if self._command_notes:
            parts.append('命令：' + '，'.join(self._command_notes))
        if waveform_error:
            parts.append(f'波形读取失败：{waveform_error}')
        return '；'.join(parts)

    def _number_value(self, value: Any, label: str) -> float:
        """把数值或变量路径解析成浮点数。"""
        if isinstance(value, str):
            value = self._lookup_path(value)
        return _as_number(value, label)

    def _build_waveforms(self, measurement: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """根据 waveform_outputs 把查询变量转换为前端图表所需的通道/XY 数据。"""
        specs = list(measurement.get('waveform_outputs') or [])
        config = measurement.get('waveform') or {}
        if not specs or not config:
            return None
        channels: List[Dict[str, Any]] = []
        config_channels = config.get('channels') or []
        for index, spec in enumerate(specs):
            data_path = str(spec.get('data') or '')
            data = self._lookup_path(data_path) if data_path else None
            if not isinstance(data, (list, tuple)) or not data:
                raise OperationError(f'波形数据 {data_path or index + 1} 为空或不是列表')
            values = [_as_number(item, f'波形数据 {data_path}') for item in data]
            x0 = self._number_value(spec.get('x0', 0.0), '波形 x0')
            dx = self._number_value(spec.get('dx', 1.0), '波形 dx')
            x_scale = float(spec.get('x_scale', 1.0) or 1.0)
            max_points = max(2, int(spec.get('max_points', 200) or 200))
            step = max(1, len(values) // max_points)
            points = [
                [round((x0 + position * dx) * x_scale, 6), round(values[position], 6)]
                for position in range(0, len(values), step)
            ][:max_points]
            label = str(spec.get('label') or '')
            if not label and index < len(config_channels):
                label = str(config_channels[index].get('label') or '')
            channels.append(
                {
                    'label': label or f'CH{index + 1}',
                    'points': points,
                    'x_unit': str(spec.get('x_unit') or 'ms'),
                }
            )
        xy: List[List[float]] = []
        if config.get('xy') and len(channels) >= 2:
            first, second = channels[0]['points'], channels[1]['points']
            length = min(len(first), len(second))
            step = max(1, length // 240)
            xy = [[first[i][1], second[i][1]] for i in range(0, length, step)]
        return {
            'title': config.get('title', ''),
            'description': config.get('description', ''),
            'channels': channels,
            'xy': xy,
        }
