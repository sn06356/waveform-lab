"""虚拟实验课程平台实时属性组。

属性组在课程状态变化时主动推送，前端可通过 WebSocket 实时更新步骤进度和最近读数。
属性只保存通用状态，课程标题、步骤结构等随当前加载的课程变化。
"""

from __future__ import annotations

from typing import Any, Dict

from pydantic import Field
from uvapi import BaseAttrGroup, TrackedDict, TrackedList, UV_APP


@UV_APP.register_attributes(
    agent_readable=['course_id', 'current_step', 'progress_percent', 'status', 'last_message']
)
class WaveformLabAttributes(BaseAttrGroup):
    """课程学习状态实时属性。"""

    course_id: str = ''
    course_title: str = ''
    current_step: str = ''
    step_title: str = ''
    progress_percent: float = 0.0
    status: str = 'running'  # running / completed / needs_revision
    quiz_passed: bool = False
    current_step_passed: bool = False
    last_message: str = ''
    measurements_count: int = 0
    power_on: bool = False
    opamp: str = ''
    latest_measurement: TrackedDict = Field(default_factory=lambda: TrackedDict({}))
    step_status: TrackedList = Field(default_factory=lambda: TrackedList([]))
    updated_at: str = ''

    def apply_state(self, course: Dict[str, Any], state: Dict[str, Any]) -> None:
        """把服务层状态同步到属性组，触发前端实时更新。"""
        self.course_id = str(course.get('id', ''))
        self.course_title = str(course.get('title', ''))
        steps = course.get('steps') or []
        step_map = {step.get('id'): step for step in steps}
        step_id = state.get('current_step', '')
        if not step_id and steps:
            step_id = steps[0].get('id', '')
        self.current_step = str(step_id)
        self.step_title = str((step_map.get(step_id) or {}).get('title', step_id))
        completed = state.get('completed_steps', []) or []
        graded_steps = [step.get('id') for step in steps if step.get('id') != 'done']
        completed_count = sum(1 for step in graded_steps if step in completed)
        self.progress_percent = round(
            min(100.0, completed_count / max(1, len(graded_steps)) * 100.0), 1
        )
        report = state.get('report') or {}
        if step_id == 'done':
            self.status = 'completed'
        elif report.get('status') == 'needs_revision':
            self.status = 'needs_revision'
        else:
            self.status = 'running'
        self.quiz_passed = bool(state.get('quiz_passed', False))
        self.current_step_passed = bool((state.get('step_passed') or {}).get(step_id, False))
        self.last_message = str(state.get('last_message', ''))
        self.measurements_count = len(state.get('records') or [])
        self.power_on = bool(state.get('power_on', False))
        components = state.get('components') or {}
        self.opamp = str(components.get('opamp', '') or '')
        self.latest_measurement = state.get('latest_measurement') or {}
        self.step_status = [
            {
                'id': step.get('id', ''),
                'title': step.get('title', ''),
                'status': (
                    'completed'
                    if step.get('id') in completed
                    else ('active' if step.get('id') == step_id else 'pending')
                ),
            }
            for step in steps
        ]
        self.updated_at = str(state.get('updated_at', ''))
