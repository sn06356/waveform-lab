"""虚拟实验课程平台的 Action 接口与 Tron Agent 暴露。

平台后端不绑定某一门具体课程：课程内容全部来自 ``backend/courses`` 下可替换的
JSON 课程包，本模块只暴露通用课程流程动作。仪器发现与操作通过 Atlas Action 完成，
AI 问答/讲解/批改通过 Tron（AI Worker）完成，失败时由课程自带的知识库与 rubric 降级。
"""

from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional

from uvapi import (
    AgentCallRisk,
    AgentConstraints,
    AgentMode,
    AgentSpec,
    AgentTool,
    Playbook,
    Step,
    UV_APP,
    UV_LOGGER,
)

from .experiment_service import ExperimentError, ExperimentService


_service_lock = threading.Lock()
_service: Optional[ExperimentService] = None


def get_experiment_service() -> ExperimentService:
    """进程级单例服务。"""
    global _service
    with _service_lock:
        if _service is None:
            _service = ExperimentService()
        return _service


# ---------------------------------------------------------------------------
# Action：课程与只读查询
# ---------------------------------------------------------------------------


@UV_APP.action(
    description='获取当前课程的完整状态：当前步骤、进度、理论值、清单、题目、记录与报告。',
    timeout=20,
    agent_call_risk=AgentCallRisk.READ,
)
def get_experiment_state() -> Dict[str, Any]:
    """返回当前课程、流程状态与测量记录等完整载荷。"""
    return get_experiment_service().get_state()


@UV_APP.action(
    description='获取当前课程的全部固定理论值、公式、容差、测量字段与可选配置。',
    timeout=20,
    agent_call_risk=AgentCallRisk.READ,
)
def get_theory_constants() -> Dict[str, Any]:
    """返回当前课程的固定理论值与标准要求。"""
    return get_experiment_service().get_theory_constants()


@UV_APP.action(
    description='列出所有可加载的课程及当前选中的课程。',
    timeout=20,
    agent_call_risk=AgentCallRisk.READ,
)
def list_courses() -> Dict[str, Any]:
    """返回课程列表、当前课程 ID 与加载错误。"""
    return get_experiment_service().list_courses()


@UV_APP.action(
    description='选择并加载指定课程，切换为该课程自己的进度（没有进度则初始化新课程状态）。',
    timeout=20,
    agent_call_risk=AgentCallRisk.CONFIG,
)
def select_course(course_id: str) -> Dict[str, Any]:
    """切换当前课程。"""
    return get_experiment_service().select_course(course_id)


@UV_APP.action(
    description='重新扫描课程目录，加载新增或修改的课程 JSON 文件。',
    timeout=20,
    agent_call_risk=AgentCallRisk.READ,
)
def reload_courses() -> Dict[str, Any]:
    """重新加载课程目录。"""
    return get_experiment_service().reload_courses()


@UV_APP.action(
    description='导入并保存一门课程 JSON（校验通过后覆盖同 ID 课程并切换到该课程）。',
    timeout=20,
)
def import_course(course_data: Dict[str, Any]) -> Dict[str, Any]:
    """导入课程 JSON（由前端课程导入入口调用）。"""
    return get_experiment_service().import_course(course_data)


@UV_APP.action(
    description='获取报告批改所需的实验上下文、测量记录与报告要求。',
    timeout=20,
    agent_call_risk=AgentCallRisk.READ,
)
def get_report_context() -> Dict[str, Any]:
    """汇总报告批改所需的课程理论、记录与报告状态。"""
    return get_experiment_service().get_report_context()


@UV_APP.action(
    description='根据已记录的实验数据生成 Markdown 格式的实验报告草稿（结论为占位内容）。',
    timeout=20,
    agent_call_risk=AgentCallRisk.READ,
)
def get_report_draft() -> Dict[str, Any]:
    """生成带理论值、实测数据和占位结论的报告草稿。"""
    return get_experiment_service().get_report_draft()


@UV_APP.action(
    description='通过 Atlas Action 查询平台仪器清单与连接状态。',
    timeout=30,
    agent_call_risk=AgentCallRisk.READ,
)
def list_atlas_instruments() -> Dict[str, Any]:
    """通过 Atlas Action 列出已注册仪器及其连接状态。"""
    return get_experiment_service().list_atlas_instruments()


@UV_APP.action(
    description='通过 Atlas Action 测试指定仪器的连接状态（device_key 来自仪器清单）。',
    timeout=40,
    agent_call_risk=AgentCallRisk.READ,
)
def test_atlas_instrument(device_key: str) -> Dict[str, Any]:
    """通过 Atlas Action 测试指定仪器的连接。"""
    return get_experiment_service().test_atlas_instrument(device_key)


# ---------------------------------------------------------------------------
# Action：课程流程与手动确认
# ---------------------------------------------------------------------------


@UV_APP.action(
    description='开始（或继续）当前课程实验并返回完整状态。',
    timeout=20,
    agent_call_risk=AgentCallRisk.CONFIG,
)
def start_experiment() -> Dict[str, Any]:
    """开始或恢复当前课程实验流程。"""
    return get_experiment_service().start_experiment()


@UV_APP.action(
    description='重置当前课程进度。会清空全部进度、测量记录和报告，属于破坏性操作。',
    timeout=20,
    agent_call_risk=AgentCallRisk.DESTRUCTIVE,
)
def reset_experiment() -> Dict[str, Any]:
    """重置当前课程进度。"""
    return get_experiment_service().reset_experiment()


@UV_APP.action(
    description='勾选/取消当前课程开场微课的观看确认（勾选后才能提交预习题）。',
    timeout=20,
    agent_call_risk=AgentCallRisk.CONFIG,
)
def mark_microcourse_watched(watched: bool = True) -> Dict[str, Any]:
    """更新微课观看确认勾选状态。"""
    return get_experiment_service().mark_microcourse_watched(watched)


@UV_APP.action(
    description='提交预习题答案（选项下标从 0 开始）。达到课程设定正确率通过，否则返回错题讲解并允许重答。',
    timeout=90,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def submit_quiz(answers: List[int]) -> Dict[str, Any]:
    """判分预习题；未达课程通过率时返回错题与知识点讲解。"""
    return get_experiment_service().submit_quiz(answers)


@UV_APP.action(
    description='勾选/取消某一步中的某个操作确认项；只记录勾选状态，不自动进入下一步。',
    timeout=20,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def confirm_checklist(
    step_id: str,
    item_id: str,
    checked: bool = True,
    option: Optional[str] = None,
) -> Dict[str, Any]:
    """更新指定步骤/选项的操作确认项状态。"""
    return get_experiment_service().confirm_checklist(step_id, item_id, checked, option)


@UV_APP.action(
    description='完成清单步骤：仅当该步骤全部必填确认项都已勾选时才能进入下一步。',
    timeout=20,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def complete_checklist(step_id: str) -> Dict[str, Any]:
    """校验全部必填确认项并完成清单步骤。"""
    return get_experiment_service().complete_checklist(step_id)


@UV_APP.action(
    description='按课程配置更换器件/组件（例如运放）：校验断电、确认与目标值后更新状态。',
    timeout=20,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def replace_component(
    step_id: str,
    component_key: str,
    target: str,
    power_off: bool = True,
    confirmed: bool = True,
    option: Optional[str] = None,
) -> Dict[str, Any]:
    """按当前课程步骤配置更换器件。"""
    return get_experiment_service().replace_component(
        step_id, component_key, target, power_off, confirmed, option
    )


@UV_APP.action(
    description='通过 Atlas Action 读取当前测量步骤的仪器数据与波形。',
    timeout=90,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def read_measurement(step_id: str, option: Optional[str] = None) -> Dict[str, Any]:
    """读取当前测量步骤的示值（通过 Atlas）。"""
    return get_experiment_service().read_measurement(step_id, option)


@UV_APP.action(
    description='提交当前步骤的测量值，后端按课程固定理论值与容差判定。需先读取测量数据。',
    timeout=30,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def submit_measurement(
    step_id: str,
    values: Dict[str, float],
    option: Optional[str] = None,
    note: str = '',
) -> Dict[str, Any]:
    """提交测量值，与课程固定理论值比较并按课程容差推进流程。"""
    return get_experiment_service().submit_measurement(step_id, values, option, note)


@UV_APP.action(
    description='通过 Atlas SCPI 控制课程配置的直流稳压电源。',
    timeout=45,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def power_supply_control(on: bool, voltage: Optional[float] = None) -> Dict[str, Any]:
    """控制课程配置的直流稳压电源。"""
    return get_experiment_service().power_supply_control(on, voltage)


@UV_APP.action(
    description='经 Atlas 执行课程 actions 中声明的通用仪器操作；电源动作会同步电源状态。',
    timeout=60,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def run_course_action(
    action_id: str,
    option: Optional[str] = None,
    confirmed: bool = True,
) -> Dict[str, Any]:
    """执行课程声明的命名仪器操作。"""
    return get_experiment_service().run_course_action(action_id, option, confirmed)


@UV_APP.action(
    description='提交实验报告并交由 Tron 按课程 rubric 批改；AI Worker 不可用时使用课程规则批改并在 source 中注明。',
    timeout=180,
    agent_call_risk=AgentCallRisk.EXECUTE,
)
def submit_report(content: str) -> Dict[str, Any]:
    """提交实验报告并调用 Tron 或课程规则批改。"""
    return get_experiment_service().submit_report(content)


@UV_APP.action(
    description='向 Tron 提问（AI Worker 不可用时返回课程知识库回答，source 注明 local/fallback）。',
    timeout=90,
)
def ask_tron(question: str, context: str = '') -> Dict[str, Any]:
    """向 Tron 提问课程相关知识（内部调用 AI Worker）。"""
    return get_experiment_service().ask_tron(question, context)


# ---------------------------------------------------------------------------
# 暴露给 Tron 的 Agent 定义
# ---------------------------------------------------------------------------


@UV_APP.register_agent()
class WaveformLabAgent(AgentSpec):
    """虚拟实验课程平台助教（课程内容可替换）。"""

    enabled = True
    preferred_mode = AgentMode.PLAN_REFLECT
    description = '虚拟实验课程平台助教：按课程 JSON 指导实验步骤、通过 Atlas 操作仪器、检查学生确认项并批改报告。'
    app_description = (
        '固定框架 + 可替换课程内容的虚拟实验课程平台。当前内置波形发生电路设计实验课程，'
        '也可加载其他课程 JSON。仪器发现/操作通过 Atlas Action 完成；AI 问答与报告批改由 Tron 完成。'
    )
    mode_description = (
        '回答实验问题时优先调用 get_experiment_state 获取当前课程、步骤和状态；'
        '固定理论值/标准必须以 get_theory_constants / get_experiment_state 返回的课程数据为准；'
        '学生需要动手确认的步骤必须先读取状态并向学生确认，不能替学生跳过勾选；'
        '任何真实仪器读数都必须来自 read_measurement 的返回，不能编造。'
    )
    constraints = AgentConstraints(disallow_parallel_actions=True, max_auto_retry=1)
    readable_attributes = []
    tools = [
        AgentTool(get_experiment_state, hint='查看当前课程、步骤、进度、电源与组件状态。'),
        AgentTool(get_theory_constants, hint='查看当前课程的固定理论值、公式、容差与测量字段。'),
        AgentTool(list_courses, hint='列出平台可加载的所有课程与当前课程。'),
        AgentTool(select_course, hint='按学生要求切换课程 ID（course_id 来自 list_courses）。'),
        AgentTool(get_report_context, hint='查看报告批改所需的实验记录与课程报告要求。'),
        AgentTool(get_report_draft, hint='生成 Markdown 实验报告草稿。'),
        AgentTool(list_atlas_instruments, hint='通过 Atlas 查询当前仪器清单与连接状态。'),
        AgentTool(test_atlas_instrument, hint='通过 Atlas 测试一台仪器的连接状态。'),
        AgentTool(start_experiment, hint='开始或继续当前课程实验。'),
        AgentTool(reset_experiment, hint='重置当前课程会清空全部进度和记录，必须先获得学生明确同意。'),
        AgentTool(mark_microcourse_watched, hint='勾选/取消学生已观看课程开场微课的确认。'),
        AgentTool(submit_quiz, hint='提交学生给出的预习题选项下标；返回正确率、错题与知识点讲解。'),
        AgentTool(confirm_checklist, hint='勾选当前步骤的某一操作确认项（只记录，不自动推进）。'),
        AgentTool(complete_checklist, hint='所有必填项都已勾选后，完成当前清单步骤进入下一步。'),
        AgentTool(replace_component, hint='按当前步骤课程配置在断电确认后更换器件。'),
        AgentTool(read_measurement, hint='通过 Atlas 读取当前测量步骤的仪器数据与波形。'),
        AgentTool(submit_measurement, hint='提交当前步骤的测量值，需先调用 read_measurement。'),
        AgentTool(power_supply_control, hint='通过 Atlas SCPI 控制当前课程配置的直流稳压电源。'),
        AgentTool(
            run_course_action,
            hint='经 Atlas 执行课程 actions 中声明的仪器操作；电源动作会同步电源状态，执行前需获得学生同意。',
        ),
        AgentTool(submit_report, hint='提交报告并按课程 rubric 批改；AI Worker 不可用时使用课程规则并在 source 中标注。'),
    ]
    playbooks = [
        Playbook(
            id='guide_experiment',
            when='学生询问当前课程怎么做、当前步骤是什么、下一步做什么，或需要介绍实验流程时',
            steps=[
                Step(
                    intent='读取当前课程状态与步骤提示',
                    actions=[get_experiment_state],
                    discipline='严格依据返回的 current_step、步骤说明和课程配置回答，不要让学生跳过步骤，不要编造仪器读数。',
                ),
                Step(
                    intent='需要解释实验原理、固定理论值或标准要求时读取课程理论常量',
                    actions=[get_theory_constants],
                    discipline='理论值与容差必须与返回的课程数据一致，不得引用其他课程的理论值。',
                ),
            ],
        ),
        Playbook(
            id='course_management',
            when='学生询问有哪些课程、要切换课程或重新加载课程时',
            steps=[
                Step(
                    intent='列出课程',
                    actions=[list_courses],
                    discipline='只从返回列表中提供课程 ID，不要猜测课程 ID。',
                ),
                Step(
                    intent='切换课程',
                    actions=[select_course],
                    discipline='切换前确认学生明确选择了课程；切换后读取 get_experiment_state 核对当前课程与进度。',
                ),
            ],
        ),
        Playbook(
            id='instrument_management',
            when='学生询问仪器是否在线、要列出仪器、测试连接或使用真实仪器测量时',
            steps=[
                Step(
                    intent='通过 Atlas 列出当前仪器',
                    actions=[list_atlas_instruments],
                    discipline='如实说明仪器状态；仪器离线时告知学生检查连接，不能伪造真实读数。',
                ),
                Step(
                    intent='测试需要使用的仪器连接',
                    actions=[test_atlas_instrument],
                    discipline='使用仪器清单中的 device_key，不要猜测设备地址。',
                ),
                Step(
                    intent='查看当前课程步骤和状态',
                    actions=[get_experiment_state],
                    discipline='需要读取测量数据时先确认当前步骤、电源和器件状态。',
                ),
            ],
        ),
        Playbook(
            id='quiz_help',
            when='学生要提交预习题答案或询问预习题知识点时',
            steps=[
                Step(
                    intent='查看当前课程与预习题状态',
                    actions=[get_experiment_state],
                    discipline='确认学生已勾选微课观看确认；答案必须来自学生本人。',
                ),
                Step(
                    intent='提交预习题答案',
                    actions=[submit_quiz],
                    discipline='选项下标必须来自学生；未达到课程通过率时把返回的 explanation 展示给学生并鼓励重答。',
                ),
            ],
        ),
        Playbook(
            id='checklist_assist',
            when='学生要求确认器材、接线、测量准备或更换器件等动手确认项时',
            steps=[
                Step(
                    intent='读取当前步骤与待确认项',
                    actions=[get_experiment_state],
                    discipline='先向学生确认已经实际完成某一项；只能勾选学生明确确认的项目，不能一次勾选全部或替学生推进。',
                ),
                Step(
                    intent='更新该确认项的勾选状态',
                    actions=[confirm_checklist],
                    discipline='step_id 和 item_id 必须来自当前课程待确认项；只记录勾选，不自动调用 complete_checklist。',
                ),
                Step(
                    intent='学生确认全部勾选完成后才完成清单步骤',
                    actions=[complete_checklist],
                    discipline='必须等全部必填项已勾选，并得到学生明确要求后再调用。',
                ),
            ],
        ),
        Playbook(
            id='measurement_assist',
            when='学生要求代读仪器数据、提交测量结果或更换器件时',
            steps=[
                Step(
                    intent='确认当前测量步骤与准备项',
                    actions=[get_experiment_state],
                    discipline='只有当前步骤是测量步骤时才能读取；需确认必填准备项已勾选、电源与器件状态满足课程要求，且仪器在线。',
                ),
                Step(
                    intent='读取测量数据和波形',
                    actions=[read_measurement],
                    discipline='把返回的仪器标签、数据来源和偏差如实告诉学生，不能修改读数。',
                ),
                Step(
                    intent='在确认学生核对后提交测量结果',
                    actions=[submit_measurement],
                    discipline='提交值必须是刚读取的数据或学生明确确认的值，不能编造。',
                ),
            ],
        ),
        Playbook(
            id='report_review',
            when='学生要求生成报告草稿、批改报告或提交实验报告时',
            steps=[
                Step(
                    intent='读取实验数据与报告上下文',
                    actions=[get_report_context],
                    discipline='只使用已有测量记录。',
                ),
                Step(
                    intent='生成报告草稿',
                    actions=[get_report_draft],
                    discipline='草稿中的结论占位需要学生补充；不能替学生编造结论数据。',
                ),
                Step(
                    intent='提交报告并批改',
                    actions=[submit_report],
                    discipline='把批改状态、缺失项和批注如实反馈给学生；needs_revision 时必须退回补全。',
                ),
            ],
        ),
    ]


UV_LOGGER.info('Waveform lab API loaded: actions and Tron agent registered', 0x100000)
