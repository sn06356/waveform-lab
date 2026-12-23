# Python Action Stub
#
# Generated at: 2026-12-21 20:26:06
# SDK Version: 1.1.1
# App Name: waveform-lab
# App Version: 0.1.0
# Author: RIGOL Technology
# Description: 波形发生电路设计实验
#
# This file is auto-generated. Do not edit manually.

from typing import Any, List, Dict, Optional, Union, Tuple
from pydantic import BaseModel
from uvapi import BaseActionProxy
from uvapi.modules import ActionInfo, AppConfig, AppDisplayInfo, AppRuntimeConfig


class ActionProxy(BaseActionProxy):
    """Action Proxy for RPC-like calls"""

    def __init__(self, target_id: str = 'ef1a118de02445f39fdba93acf54e27b', service=None):
        super().__init__(target_id, service)
        # 设置每个 action 的返回类型映射
        self._action_return_types = {
            'get_app_config': AppConfig,
            'get_experiment_state': Dict[str, Any],
            'get_theory_constants': Dict[str, Any],
            'list_courses': Dict[str, Any],
            'select_course': Dict[str, Any],
            'reload_courses': Dict[str, Any],
            'import_course': Dict[str, Any],
            'get_report_context': Dict[str, Any],
            'get_report_draft': Dict[str, Any],
            'list_atlas_instruments': Dict[str, Any],
            'test_atlas_instrument': Dict[str, Any],
            'start_experiment': Dict[str, Any],
            'reset_experiment': Dict[str, Any],
            'mark_microcourse_watched': Dict[str, Any],
            'submit_quiz': Dict[str, Any],
            'confirm_checklist': Dict[str, Any],
            'complete_checklist': Dict[str, Any],
            'replace_component': Dict[str, Any],
            'read_measurement': Dict[str, Any],
            'submit_measurement': Dict[str, Any],
            'power_supply_control': Dict[str, Any],
            'run_course_action': Dict[str, Any],
            'submit_report': Dict[str, Any],
            'ask_tron': Dict[str, Any],
        }

    def get_app_config(self) -> "AppConfig":
        """get app info"""
        return self('get_app_config')

    def get_all_action_details(self) -> "Dict[str, ActionInfo]":
        """get app action details"""
        return self('get_all_action_details')

    def get_all_attribute_groups(self) -> "List[str]":
        """get all attribute groups"""
        return self('get_all_attribute_groups')

    def trig_attributes_snapshot(self, group_name: "str") -> "bool":
        """trigger once attributes snapshot push for a group"""
        return self('trig_attributes_snapshot', group_name=group_name)

    def get_attribute(self, attribute_path: "str") -> "Any":
        """get attribute value by path"""
        return self('get_attribute', attribute_path=attribute_path)

    def set_attribute(self, attribute_path: "str", value: "Any") -> "bool":
        """set attribute value by path"""
        return self('set_attribute', attribute_path=attribute_path, value=value)

    def shutdown_app(self, reason: "str") -> "Any":
        """shutdown app"""
        return self('shutdown_app', reason=reason)

    def get_experiment_state(self) -> "Dict[str, Any]":
        """获取当前课程的完整状态：当前步骤、进度、理论值、清单、题目、记录与报告。"""
        return self('get_experiment_state', _timeout=20)

    def get_theory_constants(self) -> "Dict[str, Any]":
        """获取当前课程的全部固定理论值、公式、容差、测量字段与可选配置。"""
        return self('get_theory_constants', _timeout=20)

    def list_courses(self) -> "Dict[str, Any]":
        """列出所有可加载的课程及当前选中的课程。"""
        return self('list_courses', _timeout=20)

    def select_course(self, course_id: "str") -> "Dict[str, Any]":
        """选择并加载指定课程，切换为该课程自己的进度（没有进度则初始化新课程状态）。"""
        return self('select_course', course_id=course_id, _timeout=20)

    def reload_courses(self) -> "Dict[str, Any]":
        """重新扫描课程目录，加载新增或修改的课程 JSON 文件。"""
        return self('reload_courses', _timeout=20)

    def import_course(self, course_data: "Dict[str, Any]") -> "Dict[str, Any]":
        """导入并保存一门课程 JSON（校验通过后覆盖同 ID 课程并切换到该课程）。"""
        return self('import_course', course_data=course_data, _timeout=20)

    def get_report_context(self) -> "Dict[str, Any]":
        """获取报告批改所需的实验上下文、测量记录与报告要求。"""
        return self('get_report_context', _timeout=20)

    def get_report_draft(self) -> "Dict[str, Any]":
        """根据已记录的实验数据生成 Markdown 格式的实验报告草稿（结论为占位内容）。"""
        return self('get_report_draft', _timeout=20)

    def list_atlas_instruments(self) -> "Dict[str, Any]":
        """通过 Atlas Action 查询平台仪器清单与连接状态。"""
        return self('list_atlas_instruments', _timeout=30)

    def test_atlas_instrument(self, device_key: "str") -> "Dict[str, Any]":
        """通过 Atlas Action 测试指定仪器的连接状态（device_key 来自仪器清单）。"""
        return self('test_atlas_instrument', device_key=device_key, _timeout=40)

    def start_experiment(self) -> "Dict[str, Any]":
        """开始（或继续）当前课程实验并返回完整状态。"""
        return self('start_experiment', _timeout=20)

    def reset_experiment(self) -> "Dict[str, Any]":
        """重置当前课程进度。会清空全部进度、测量记录和报告，属于破坏性操作。"""
        return self('reset_experiment', _timeout=20)

    def mark_microcourse_watched(self, watched: "bool") -> "Dict[str, Any]":
        """勾选/取消当前课程开场微课的观看确认（勾选后才能提交预习题）。"""
        return self('mark_microcourse_watched', watched=watched, _timeout=20)

    def submit_quiz(self, answers: "List[int]") -> "Dict[str, Any]":
        """提交预习题答案（选项下标从 0 开始）。达到课程设定正确率通过，否则返回错题讲解并允许重答。"""
        return self('submit_quiz', answers=answers, _timeout=90)

    def confirm_checklist(self, step_id: "str", item_id: "str", checked: "bool", option: "Optional[str]") -> "Dict[str, Any]":
        """勾选/取消某一步中的某个操作确认项；只记录勾选状态，不自动进入下一步。"""
        return self('confirm_checklist', step_id=step_id, item_id=item_id, checked=checked, option=option, _timeout=20)

    def complete_checklist(self, step_id: "str") -> "Dict[str, Any]":
        """完成清单步骤：仅当该步骤全部必填确认项都已勾选时才能进入下一步。"""
        return self('complete_checklist', step_id=step_id, _timeout=20)

    def replace_component(self, step_id: "str", component_key: "str", target: "str", power_off: "bool", confirmed: "bool", option: "Optional[str]") -> "Dict[str, Any]":
        """按课程配置更换器件/组件（例如运放）：校验断电、确认与目标值后更新状态。"""
        return self('replace_component', step_id=step_id, component_key=component_key, target=target, power_off=power_off, confirmed=confirmed, option=option, _timeout=20)

    def read_measurement(self, step_id: "str", option: "Optional[str]") -> "Dict[str, Any]":
        """通过 Atlas Action 读取当前测量步骤的仪器数据与波形。"""
        return self('read_measurement', step_id=step_id, option=option, _timeout=90)

    def submit_measurement(self, step_id: "str", values: "Dict[str, float]", option: "Optional[str]", note: "str") -> "Dict[str, Any]":
        """提交当前步骤的测量值，后端按课程固定理论值与容差判定。需先读取测量数据。"""
        return self('submit_measurement', step_id=step_id, values=values, option=option, note=note, _timeout=30)

    def power_supply_control(self, on: "bool", voltage: "Optional[float]") -> "Dict[str, Any]":
        """通过 Atlas SCPI 控制课程配置的直流稳压电源。"""
        return self('power_supply_control', on=on, voltage=voltage, _timeout=45)

    def run_course_action(self, action_id: "str", option: "Optional[str]", confirmed: "bool") -> "Dict[str, Any]":
        """经 Atlas 执行课程 actions 中声明的通用仪器操作；电源动作会同步电源状态。"""
        return self('run_course_action', action_id=action_id, option=option, confirmed=confirmed, _timeout=60)

    def submit_report(self, content: "str") -> "Dict[str, Any]":
        """提交实验报告并交由 Tron 按课程 rubric 批改；AI Worker 不可用时使用课程规则批改并在 source 中注明。"""
        return self('submit_report', content=content, _timeout=180)

    def ask_tron(self, question: "str", context: "str") -> "Dict[str, Any]":
        """向 Tron 提问（AI Worker 不可用时返回课程知识库回答，source 注明 local/fallback）。"""
        return self('ask_tron', question=question, context=context, _timeout=90)
