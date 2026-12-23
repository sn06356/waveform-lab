"""Tron（AI Worker）交互与课程驱动的本地降级知识库。

所有 AI 能力都优先通过平台的 ``uvapp_srv_aiworker`` 调用 Tron：
- 预习题错题知识点讲解：``call_llm``（纯文本生成）
- 实验问答：``call_llm``
- 报告批改：``call_llm`` + json_schema，返回结构化批改结果

AI Worker 不在线或调用失败时，使用课程 JSON 中的知识库/批改 rubric 作为降级，
并在返回值中以 ``source='fallback'`` 明确标注，不冒充 Tron 的回答。
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from uvapi import BaseActionProxy, UV_LOGGER

from .atlas_client import AI_WORKER_APP_ID


class AIService:
    """Tron 调用封装 + 课程配置驱动的本地降级。"""

    def __init__(self, enabled: bool = True) -> None:
        """初始化 AI 服务并记录 AI Worker 应用 ID。"""
        self.enabled = enabled
        self.app_id = AI_WORKER_APP_ID

    # ------------------------------------------------------------------
    # 底层调用
    # ------------------------------------------------------------------
    def _call_llm(
        self,
        prompt: str,
        *,
        output_format: str = 'text',
        json_schema: Optional[Dict[str, Any]] = None,
        timeout: float = 60.0,
    ) -> Optional[Any]:
        """调用 Tron 的 call_llm；失败时返回 None，由调用方降级。"""
        if not self.enabled:
            return None
        service = getattr(BaseActionProxy, 'SERVICE_OBJ', None)
        if service is None or service.status != service.ServiceStatus.RUNNING:
            return None
        try:
            proxy = BaseActionProxy(target_id=self.app_id)
            kwargs: Dict[str, Any] = {'user_prompt': prompt, 'output_format': output_format}
            if json_schema is not None:
                kwargs['json_schema'] = json_schema
            raw = proxy.execute('call_llm', context=kwargs, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - 失败时降级
            UV_LOGGER.warning(f'Tron call_llm 不可用，使用本地降级：{exc}', 0x100002)
            return None
        try:
            if isinstance(raw, dict):
                content = raw.get('content')
                if content is None and 'result' in raw and isinstance(raw['result'], dict):
                    content = raw['result'].get('content')
                if content is None:
                    content = raw
                if output_format == 'json' and isinstance(content, str):
                    content = self._parse_json_text(content)
                return content
            return raw
        except Exception as exc:  # noqa: BLE001
            UV_LOGGER.warning(f'解析 Tron 返回失败：{exc}', 0x100003)
            return None

    @staticmethod
    def _parse_json_text(text: str) -> Optional[Any]:
        """从可能带 ```json 代码围栏的文本中提取 JSON。"""
        cleaned = text.strip()
        cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned, flags=re.I)
        cleaned = re.sub(r'\s*```$', '', cleaned)
        try:
            return json.loads(cleaned)
        except Exception:  # noqa: BLE001
            match = re.search(r'\{.*\}', cleaned, re.S)
            if match:
                try:
                    return json.loads(match.group(0))
                except Exception:  # noqa: BLE001
                    return None
            return None

    # ------------------------------------------------------------------
    # 课程摘要
    # ------------------------------------------------------------------
    @staticmethod
    def _course_brief(course: Dict[str, Any]) -> str:
        """把课程固定理论值与标准整理成供 AI 使用的简要文本。"""
        lines: List[str] = [f'课程名称：{course.get("title", "")}']
        if course.get('description'):
            lines.append(f'课程说明：{course["description"]}')
        theory = course.get('theory') or {}
        for constant in theory.get('constants') or []:
            lines.append(f'固定常量：{constant.get("label", constant.get("key"))} = {constant.get("value")} {constant.get("unit", "")}'.rstrip())
        for formula in theory.get('formulas') or []:
            lines.append(f'固定公式：{formula.get("label", formula.get("id"))}：{formula.get("expression", "")}')
        lines.append(f'判定容差：±{theory.get("tolerance_percent", 10)}%（课程中另有说明的步骤除外）')
        for step in course.get('steps') or []:
            if step.get('kind') != 'measure':
                continue
            measurement = step.get('measurement') or {}
            field_map = {field['key']: field for field in measurement.get('fields') or []}
            lines.append(f'步骤「{step.get("title", step.get("id"))}」：')
            option_set = measurement.get('option_set')
            if option_set:
                for option in option_set.get('options') or []:
                    pieces = []
                    for key, value in (option.get('theory') or {}).items():
                        field = field_map.get(key, {})
                        pieces.append(f'{field.get("label", key)}={value}{field.get("unit", "")}')
                    lines.append(f'  - {option.get("label", option.get("value"))}：' + '，'.join(pieces))
            elif measurement.get('theory'):
                pieces = []
                for key, value in measurement['theory'].items():
                    field = field_map.get(key, {})
                    pieces.append(f'{field.get("label", key)}={value}{field.get("unit", "")}')
                lines.append('  - ' + '，'.join(pieces))
        return '\n'.join(lines)

    @staticmethod
    def _rubric_brief(course: Dict[str, Any]) -> str:
        """把课程报告 rubric 整理成自然语言要求。"""
        rubric = ((course.get('report') or {}).get('rubric') or {})
        lines: List[str] = []
        formulas = [item.get('label') for item in rubric.get('formulas') or []]
        if formulas:
            lines.append('必须包含的公式：' + '；'.join(str(x) for x in formulas))
        terms = [item.get('label') for item in rubric.get('required_terms') or []]
        if terms:
            lines.append('必须包含的内容：' + '；'.join(str(x) for x in terms))
        conclusion = rubric.get('conclusion_pattern')
        if conclusion:
            lines.append('必须包含明确的实验结论，并说明测量结果与理论值的关系或误差情况。')
        if rubric.get('min_data_values'):
            lines.append(f'至少包含 {rubric["min_data_values"]} 个带单位的实验数据。')
        if rubric.get('min_length'):
            lines.append(f'报告正文不少于 {rubric["min_length"]} 字。')
        return '\n'.join(lines)

    @staticmethod
    def _records_brief(report_context: Dict[str, Any]) -> str:
        """整理学生测量记录摘要。"""
        records = report_context.get('records') or []
        if not records:
            return '学生尚未提交测量记录。'
        lines = ['学生测量记录：']
        for record in records:
            option_label = record.get('option_label') or record.get('option') or '-'
            values = record.get('values') or {}
            lines.append(f'- {record.get("step_title", record.get("step_id", ""))}（{option_label}）：{values}')
        return '\n'.join(lines)

    # ------------------------------------------------------------------
    # 预习题错题讲解
    # ------------------------------------------------------------------
    @staticmethod
    def fallback_quiz_explanation(course: Dict[str, Any], wrong_items: List[Dict[str, Any]]) -> str:
        """本地降级：根据错题主题与课程解析生成知识点讲解。"""
        if not wrong_items:
            return '本次预习题全部正确，已掌握相关知识点，可以进入下一步。'
        pass_percent = (course.get('quiz') or {}).get('pass_percent', 60)
        topics = [str(item.get('topic') or item.get('id') or '') for item in wrong_items]
        lines = [f'本次需要复习的知识点：{"、".join(topics)}。']
        for item in wrong_items:
            topic = item.get('topic') or item.get('id') or ''
            lines.append(f'\n【{topic}】{item.get("question", "")}')
            correct_text = item.get('correct_text')
            if correct_text:
                lines.append(f'正确答案：{correct_text}')
            if item.get('explanation'):
                lines.append(f'解析：{item["explanation"]}')
            if item.get('knowledge'):
                lines.append(f'知识点提示：{item["knowledge"]}')
        lines.append(f'\n建议复习以上内容后重新作答，达到 {pass_percent:g}% 正确率即可进入下一步。')
        return '\n'.join(lines)

    def explain_quiz(
        self,
        course: Dict[str, Any],
        wrong_items: List[Dict[str, Any]],
    ) -> Tuple[str, str]:
        """请求 Tron 讲解错题；失败时返回课程解析组成的本地讲解。"""
        local = self.fallback_quiz_explanation(course, wrong_items)
        if not wrong_items:
            return local, 'local'
        if not self.enabled:
            return local, 'local'
        pass_percent = (course.get('quiz') or {}).get('pass_percent', 60)
        prompt = (
            f'你是《{course.get("title", "")}》课程的助教。学生预习题未达到 {pass_percent:g}% 的正确率，'
            '请针对做错的知识点推送简明讲解，每题给出正确概念和常见误区，语气友好，控制在 500 字以内。\n'
            '以下是错题信息（JSON）：\n'
            + json.dumps(wrong_items, ensure_ascii=False)
        )
        content = self._call_llm(prompt, timeout=60.0)
        if isinstance(content, str) and content.strip():
            return content.strip(), 'tron'
        return local, 'fallback'

    # ------------------------------------------------------------------
    # 实验问答
    # ------------------------------------------------------------------
    @staticmethod
    def fallback_answer(course: Dict[str, Any], question: str, state_brief: str) -> str:
        """本地降级：按课程 assistant.knowledge 关键词库回答问题。"""
        assistant = course.get('assistant') or {}
        q = question.lower()
        best: Optional[Dict[str, Any]] = None
        best_score = 0
        for entry in assistant.get('knowledge') or []:
            keywords = [str(keyword).lower() for keyword in (entry.get('keywords') or []) if str(keyword)]
            score = sum(1 for keyword in keywords if keyword in q)
            if score > best_score:
                best = entry
                best_score = score
        if best is not None and best.get('answer'):
            return str(best['answer']).replace('{state_brief}', state_brief).replace('{course_title}', str(course.get('title', '')))
        default = assistant.get('default_answer')
        if not default:
            default = '建议按照左侧步骤依次完成当前课程的操作。当前状态：{state_brief}'
        return str(default).replace('{state_brief}', state_brief).replace('{course_title}', str(course.get('title', '')))

    def answer_question(
        self,
        course: Dict[str, Any],
        question: str,
        context: str,
        state_brief: str,
    ) -> Tuple[str, str]:
        """请求 Tron 回答实验问题；失败时回退到课程知识库。"""
        local = self.fallback_answer(course, question, state_brief)
        if not self.enabled:
            return local, 'local'
        prompt = (
            f'你是《{course.get("title", "")}》课程的助教，名字叫 Tron。请根据课程固定理论值、标准和当前状态回答学生问题。'
            '不要编造仪器读数，也不要建议绕过平台仪器管理；涉及真实仪器操作时提醒学生使用页面中的'
            'Atlas 读取功能。回答控制在 350 字以内。\n'
            f'{self._course_brief(course)}\n'
            f'当前实验上下文：{context or "无"}\n当前状态：{state_brief}\n学生问题：{question}'
        )
        content = self._call_llm(prompt, timeout=60.0)
        if isinstance(content, str) and content.strip():
            return content.strip(), 'tron'
        return local, 'fallback'

    # ------------------------------------------------------------------
    # 报告批改
    # ------------------------------------------------------------------
    REPORT_SCHEMA: Dict[str, Any] = {
        'type': 'object',
        'properties': {
            'status': {'type': 'string', 'enum': ['pass', 'needs_revision']},
            'score': {'type': 'number'},
            'summary': {'type': 'string'},
            'comments': {'type': 'array', 'items': {'type': 'string'}},
            'missing': {'type': 'array', 'items': {'type': 'string'}},
        },
        'required': ['status', 'summary', 'comments'],
    }

    def grade_report(
        self,
        course: Dict[str, Any],
        content: str,
        report_context: Dict[str, Any],
    ) -> Dict[str, Any]:
        """调用 Tron 按课程 rubric 批改报告；失败时使用本地规则。"""
        local = self.fallback_grade_report(course, content, report_context)
        if not self.enabled:
            local['source'] = 'local'
            return local
        prompt = (
            f'你是《{course.get("title", "")}》课程的批改老师。请严格按课程报告要求批改学生提交的实验报告。'
            '报告缺少必需公式、数据或明确结论时 status 必须为 needs_revision，并在 missing/comments 中指出需要补全的内容；'
            '只有少量表述或分析建议时给出批注但 status 可为 pass。请只输出 JSON，字段：status、score、summary、comments、missing。\n'
            f'课程固定理论值与标准：\n{self._course_brief(course)}\n'
            f'报告批改要求：\n{self._rubric_brief(course)}\n'
            f'{self._records_brief(report_context)}\n'
            f'学生报告：\n{content}'
        )
        raw = self._call_llm(
            prompt,
            output_format='json',
            json_schema=self.REPORT_SCHEMA,
            timeout=120.0,
        )
        if isinstance(raw, str):
            raw = self._parse_json_text(raw)
        if isinstance(raw, dict) and raw.get('status') in ('pass', 'needs_revision'):
            comments = raw.get('comments') or []
            if isinstance(comments, str):
                comments = [comments]
            try:
                score = float(raw.get('score', 100 if raw['status'] == 'pass' else 60))
            except (TypeError, ValueError):
                score = 100.0 if raw['status'] == 'pass' else 60.0
            return {
                'status': raw['status'],
                'score': score,
                'summary': str(raw.get('summary', '')),
                'comments': [str(c) for c in comments],
                'missing': [str(m) for m in (raw.get('missing') or [])],
                'source': 'tron',
            }
        local['source'] = 'fallback'
        return local

    @staticmethod
    def fallback_grade_report(
        course: Dict[str, Any],
        content: str,
        report_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """本地规则批改：按课程 report.rubric 检查公式、数据、结论与占位内容。"""
        del report_context  # 规则本身只依赖课程 rubric 与报告正文
        text = (content or '').strip()
        rubric = ((course.get('report') or {}).get('rubric') or {})
        report_cfg = course.get('report') or {}
        missing: List[str] = []
        comments: List[str] = []

        min_length = int(rubric.get('min_length', 80) or 0)
        if len(text) < min_length:
            missing.append(f'报告内容过短（当前 {len(text)} 字，至少需要 {min_length} 字），请补充完整的实验过程、数据与结论。')

        for item in rubric.get('formulas') or []:
            patterns = [str(p) for p in item.get('patterns') or []]
            if not any(re.search(pattern, text, re.I | re.S) for pattern in patterns):
                missing.append(f'缺少必需公式：{item.get("label", "")}。')

        for item in rubric.get('required_terms') or []:
            patterns = [str(p) for p in item.get('patterns') or []]
            if not any(re.search(pattern, text, re.I | re.S) for pattern in patterns):
                missing.append(f'缺少必要的实验内容：{item.get("label", "")}。')

        unit_pattern = rubric.get('unit_pattern')
        if unit_pattern:
            data_items = re.findall(str(unit_pattern), text, re.I)
            min_values = int(rubric.get('min_data_values', 0) or 0)
            if len(data_items) < min_values:
                missing.append(f'缺少足够的实验测量数据（至少需要 {min_values} 个带单位的数据，并注明单位）。')

        conclusion_pattern = rubric.get('conclusion_pattern')
        placeholder = str(report_cfg.get('conclusion_placeholder') or '').strip()
        placeholder_hit = bool(placeholder and placeholder in text)
        if placeholder_hit or any(token in text for token in ('请在此补充实验结论', '待补充', 'TODO', '（请补充）', '(请补充)')):
            missing.append('实验结论仍为占位内容，请结合测量数据补全结论。')
        elif conclusion_pattern and not re.search(str(conclusion_pattern), text, re.I | re.S):
            missing.append('缺少明确的实验结论，请说明测量结果与理论值的关系及误差情况。')

        if missing:
            return {
                'status': 'needs_revision',
                'score': 55.0,
                'summary': '报告不完整，已退回，请补全后再提交。',
                'comments': list(missing),
                'missing': missing,
                'source': 'local',
            }

        for item in rubric.get('comments') or []:
            pattern = str(item.get('pattern') or '')
            text_hint = str(item.get('text') or '')
            if pattern and text_hint and not re.search(pattern, text, re.I | re.S):
                comments.append(text_hint)
        score = 100.0 if not comments else 90.0
        return {
            'status': 'pass',
            'score': score,
            'summary': '课程要求的公式、数据和结论齐全，报告合格。' + ('以下为少量批注建议。' if comments else ''),
            'comments': comments,
            'missing': [],
            'source': 'local',
        }
