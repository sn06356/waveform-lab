"""Atlas 仪器管理与操作客户端。

所有真实仪器操作都通过 ``BaseActionProxy`` 调用 Atlas 应用的 Action 完成：
- 仪器发现/查询：``instrument_tree_search`` / ``insTree_summary_get``
- 连接测试：``instrument_test_connection``
- 独占会话：``session_request_device`` / ``session_release_device``
- 命令执行：``scpi_execute`` / ``scpi_batch_execute``

本模块不直接使用 PyVISA 访问真实仪器，避免绕过平台的仪器管理。
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

from uvapi import BaseActionProxy, PLATFORM_INTERNAL_APPIDS, UV_LOGGER


ATLAS_APP_ID = getattr(PLATFORM_INTERNAL_APPIDS, 'UVAPP_INSTRUMENT_MANAGER', 'd0a9a7f6473948c6b5ee204c4d4dea10')
ATLAS_APP_ID = getattr(ATLAS_APP_ID, 'value', ATLAS_APP_ID)
AI_WORKER_APP_ID = getattr(PLATFORM_INTERNAL_APPIDS, 'UVAPP_SRV_AIWORKER', 'd61cc09a1d8a48198ff5b6ab81dcbfd2')
AI_WORKER_APP_ID = getattr(AI_WORKER_APP_ID, 'value', AI_WORKER_APP_ID)


class AtlasError(RuntimeError):
    """Atlas 调用失败或仪器不可用。"""


def _as_dict(value: Any) -> Dict[str, Any]:
    """把 Atlas 返回的 pydantic 对象/字典统一成字典。"""
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if hasattr(value, 'model_dump'):
        try:
            return value.model_dump()
        except Exception:  # pragma: no cover - 防御
            pass
    if hasattr(value, '__dict__'):
        return {k: v for k, v in vars(value).items() if not k.startswith('_')}
    return {}


class AtlasClient:
    """Atlas Action 的轻量封装。"""

    def __init__(self, app_id: Optional[str] = None) -> None:
        """初始化 Atlas 客户端并确定目标应用 ID。"""
        self.app_id = app_id or ATLAS_APP_ID

    # ------------------------------------------------------------------
    # 代理基础
    # ------------------------------------------------------------------
    def _proxy(self) -> BaseActionProxy:
        # 未在 uvapp 平台进程内运行（例如离线测试）时，BaseActionProxy 构造会抛错，
        # 且其析构函数在对象未完成初始化时会产生无意义的异常日志；这里提前检查。
        service = getattr(BaseActionProxy, 'SERVICE_OBJ', None)
        if service is None or service.status != service.ServiceStatus.RUNNING:
            raise AtlasError(f'无法连接 Atlas 应用（{self.app_id}）：当前不在 uvapp 平台进程内运行')
        try:
            return BaseActionProxy(target_id=self.app_id)
        except Exception as exc:  # pragma: no cover - 依赖平台运行时
            raise AtlasError(f'无法连接 Atlas 应用（{self.app_id}）：{exc}') from exc

    def _call(self, action_name: str, timeout: float = 15.0, **kwargs: Any) -> Any:
        try:
            proxy = self._proxy()
            return getattr(proxy, action_name)(_timeout=timeout, **kwargs)
        except AtlasError:
            raise
        except Exception as exc:
            raise AtlasError(f'调用 Atlas action {action_name} 失败：{exc}') from exc

    def call_action(self, action_name: str, timeout: float = 15.0, **kwargs: Any) -> Any:
        """调用课程允许的只读 Atlas Action（供通用操作执行器使用）。"""
        return self._call(action_name, timeout=timeout, **kwargs)

    # ------------------------------------------------------------------
    # 仪器清单和管理
    # ------------------------------------------------------------------
    def list_instruments(self, filter_text: str = '') -> List[Dict[str, Any]]:
        """调用 Atlas 查询仪器树，返回扁平化后的仪器列表。"""
        raw = self._call('instrument_tree_search', timeout=15.0, filter=filter_text)
        data = _as_dict(raw)
        categories = data.get('categories') or data.get('result', {}).get('categories') or []
        instruments: List[Dict[str, Any]] = []
        for category in categories:
            cat = _as_dict(category)
            for child in cat.get('children') or []:
                instruments.append(self._flatten_instrument(_as_dict(child), str(cat.get('label', ''))))
        return instruments

    def summary(self) -> Dict[str, Any]:
        """调用 Atlas 获取仪器汇总。"""
        return _as_dict(self._call('insTree_summary_get', timeout=15.0))

    @staticmethod
    def _flatten_instrument(item: Dict[str, Any], category: str) -> Dict[str, Any]:
        status = _as_dict(item.get('status'))
        device_info = _as_dict(item.get('deviceInfo'))
        return {
            'key': item.get('key') or item.get('visaResourceString') or '',
            'label': item.get('label') or device_info.get('model') or '',
            'category': category or item.get('category', ''),
            'visaResourceString': item.get('visaResourceString') or item.get('key') or '',
            'connection': status.get('connection', item.get('connection', 'UNKNOWN')),
            'health': status.get('health', item.get('health', 'UNKNOWN')),
            'isLocked': bool(status.get('isLocked', False)),
            'model': device_info.get('model', item.get('model', '')),
            'manufacturer': device_info.get('manufacturer', item.get('manufacturer', '')),
            'seriesCode': device_info.get('seriesCode', item.get('seriesCode', '')),
            'instrumentType': device_info.get('instrumentType', item.get('instrumentType', '')),
            'serialNumber': device_info.get('serialNumber', ''),
            'supportsSCPI': bool(_as_dict(item.get('capabilities')).get('supportsSCPI', True)),
        }

    def get_detail(self, device_key: str, max_bytes: int = 8192) -> Dict[str, Any]:
        """读取指定仪器的详细信息。"""
        raw = self._call('instrument_detail_get', timeout=15.0, device_key=device_key, max_bytes=max_bytes)
        data = _as_dict(raw)
        instrument = _as_dict(data.get('instrument'))
        if instrument:
            return self._flatten_instrument(instrument, '')
        return data

    def test_instrument(self, device_key: str) -> Dict[str, Any]:
        """请求 Atlas 测试指定仪器的连接状态。"""
        raw = self._call('instrument_test_connection', timeout=25.0, devicekey_or_ResourceStr=device_key)
        data = _as_dict(raw)
        if isinstance(raw, bool):
            data = {'success': raw}
        return data

    def discover_instruments(self, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """启动一次 Atlas 仪器发现（L2）。"""
        return _as_dict(self._call('discovery_start', timeout=35.0, config=config or {}))

    def stop_discovery(self) -> Dict[str, Any]:
        """请求 Atlas 停止仪器发现。"""
        return _as_dict(self._call('discovery_stop', timeout=15.0))

    def find_instruments(self, instrument_type: str) -> List[Dict[str, Any]]:
        """按仪器类型筛选 Atlas 中已注册的仪器。"""
        wanted = instrument_type.upper()
        return [i for i in self.list_instruments() if str(i.get('instrumentType', '')).upper() == wanted]

    def find_instrument(self, instrument_type: str) -> Optional[Dict[str, Any]]:
        """返回指定类型的第一台仪器，不存在时返回 None。"""
        found = self.find_instruments(instrument_type)
        return found[0] if found else None

    # ------------------------------------------------------------------
    # SCPI 执行
    # ------------------------------------------------------------------
    def scpi_execute(self, device_key: str, command: str, timeout_ms: int = 5000) -> Dict[str, Any]:
        """调用 Atlas scpi_execute 执行一条 SCPI 命令。

        Atlas 的返回可能是 ``{success, response, error}``；这里统一成该结构，
        解析不到时抛出 AtlasError，避免把未知响应当作有效数据。
        """
        raw = self._call(
            'scpi_execute',
            timeout=max(20.0, timeout_ms / 1000.0 + 15.0),
            device_key=device_key,
            command=command,
            is_history=False,
            scpi_timeout=int(timeout_ms),
        )
        return self._normalize_scpi_result(raw, command)

    @staticmethod
    def _normalize_scpi_result(raw: Any, command: str) -> Dict[str, Any]:
        if isinstance(raw, str):
            return {'success': True, 'response': raw, 'error': '', 'command': command}
        data = _as_dict(raw)
        if not data:
            raise AtlasError(f'Atlas scpi_execute 返回为空：{command}')
        success = data.get('success')
        if success is None:
            success = data.get('isSuccess', data.get('ok'))
        response = data.get('response')
        if response is None:
            response = data.get('result', data.get('data'))
        error = data.get('error') or data.get('message', '')
        if success is True or (success is None and response is not None and not error):
            return {'success': True, 'response': response, 'error': '', 'command': command}
        return {
            'success': False,
            'response': response,
            'error': str(error or 'Atlas scpi_execute 执行失败'),
            'command': command,
        }

    def scpi_batch(self, device_key: str, commands: List[str], timeout_ms: int = 5000) -> Dict[str, Any]:
        """批量执行 SCPI 命令并规范化返回结果。"""
        raw = self._call(
            'scpi_batch_execute',
            timeout=max(20.0, timeout_ms / 1000.0 + 15.0),
            device_key=device_key,
            commands=commands,
            is_history=False,
            scpi_timeout=int(timeout_ms),
        )
        return self._normalize_scpi_result(raw, ';'.join(commands))

    def must_scpi(self, device_key: str, command: str, timeout_ms: int = 5000) -> Any:
        """执行 SCPI 命令，失败时抛出 AtlasError。"""
        result = self.scpi_execute(device_key, command, timeout_ms)
        if not result['success']:
            raise AtlasError(f'SCPI 命令失败（{device_key}）：{command} -> {result["error"]}')
        return result['response']

    # ------------------------------------------------------------------
    # 设备占用会话
    # ------------------------------------------------------------------
    def request_session(self, device_key: str) -> None:
        """请求占用指定仪器会话。"""
        try:
            result = self._call('session_request_device', timeout=15.0, device_key=device_key)
            data = _as_dict(result)
            if isinstance(result, bool) and not result:
                raise AtlasError(f'Atlas 拒绝占用仪器：{device_key}')
            if data and data.get('success') is False:
                raise AtlasError(f'Atlas 拒绝占用仪器：{device_key}，{data}')
        except AtlasError:
            raise

    def release_session(self, device_key: str) -> None:
        """释放指定仪器会话。"""
        try:
            self._call('session_release_device', timeout=15.0, device_key=device_key)
        except Exception as exc:  # pragma: no cover - 释放失败只记录
            UV_LOGGER.warning(f'释放仪器会话失败 {device_key}: {exc}', 0x100001)

    @staticmethod
    def require_available(instrument: Dict[str, Any]) -> None:
        """检查仪器是否在线/支持 SCPI；返回明确错误而非伪造数据。"""
        key = instrument.get('key') or instrument.get('visaResourceString') or ''
        connection = str(instrument.get('connection', 'UNKNOWN')).upper()
        if connection not in ('AVAILABLE', 'CONNECTED', 'ONLINE'):
            raise AtlasError(
                f'仪器 {instrument.get("label") or key} 当前状态为 {connection}，未连接。'
                '请先在 Atlas 中检查电源/网线并点击“测试连接”，待仪器在线后再读取真实数据。'
            )
        if not instrument.get('supportsSCPI', True):
            raise AtlasError(f'仪器 {instrument.get("label") or key} 不支持 SCPI 控制，无法自动读取。')


# ---------------------------------------------------------------------------
# 数值/波形解析工具
# ---------------------------------------------------------------------------

_NUMBER_RE = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')


def parse_number(value: Any, unit_scale: float = 1.0) -> float:
    """解析 SCPI 返回的数值；支持纯数字、科学计数法和带单位的字符串。"""
    if isinstance(value, (int, float)):
        return float(value) * unit_scale
    if value is None:
        raise AtlasError('仪器返回为空，无法解析数值')
    text = str(value).strip()
    if not text:
        raise AtlasError('仪器返回空字符串，无法解析数值')
    match = _NUMBER_RE.search(text)
    if not match:
        raise AtlasError(f'仪器返回值不是数值：{text!r}')
    return float(match.group(0)) * unit_scale


def parse_number_list(response: Any) -> List[float]:
    """解析 :WAVeform:DATA? 的 ASCII 数据（逗号/空白分隔）。"""
    if isinstance(response, (list, tuple)):
        return [float(x) for x in response]
    if response is None:
        raise AtlasError('波形数据为空')
    text = str(response).strip().strip('"')
    numbers = _NUMBER_RE.findall(text)
    if not numbers:
        raise AtlasError('未能从示波器响应中解析波形数据')
    return [float(x) for x in numbers]


if __name__ == '__main__':  # pragma: no cover
    print(math.pi)
