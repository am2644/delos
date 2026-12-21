import json
import uuid

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.graph import analyze_and_score_lead
from app.agent.state import LeadAnalysisSchema, extract_json_payload
from app.config import get_settings
from app.repositories import ReadOnlyShowroomRepo, ScopedLeadRepo

SAMPLE_ANALYSIS = {
    "customer_name": "Omar",
    "phone": "07501112233",
    "city": "Baghdad",
    "space_type": "Kitchen",
    "area_sqm": 20,
    "preferred_style": "Modern",
    "budget_tier": "premium",
    "estimated_budget": 15000,
    "intent_score": 80,
    "labels": ["kitchen", "baghdad", "high-budget"],
    "status": "hot",
    "ai_summary": "Omar wants a modern kitchen in Baghdad and is ready to visit.",
}

RAW_JSON = json.dumps(SAMPLE_ANALYSIS, ensure_ascii=False)


class _StructuredAnalyzer:
    """Stub analyzer exposing only with_structured_output, like the graph expects."""

    def __init__(self, result):
        self.result = result
        self.kwargs = None

    def with_structured_output(self, schema, **kwargs):  # noqa: ANN001
        self.kwargs = kwargs
        outer = self

        class _Structured:
            async def ainvoke(self, messages, config=None, **kw):  # noqa: ANN001
                return outer.result

        return _Structured()


@pytest.mark.parametrize(
    "payload",
    [
        RAW_JSON,
        f"```json\n{RAW_JSON}\n```",
        f"```\n{RAW_JSON}\n```",
        f"Sure, here is the analysis:\n```json\n{RAW_JSON}\n```\nDone.",
    ],
)
def test_lead_analysis_parses_raw_and_fenced_json(payload):
    analysis = LeadAnalysisSchema.model_validate_json(extract_json_payload(payload))
    assert analysis.customer_name == "Omar"
    assert analysis.phone == "07501112233"
    assert analysis.city == "Baghdad"
    assert analysis.space_type == "Kitchen"
    assert analysis.area_sqm == 20.0
    assert analysis.status == "hot"


def test_parse_llm_json_handles_raw_and_fenced_responses():
    for payload in (RAW_JSON, f"```json\n{RAW_JSON}\n```"):
        analysis = LeadAnalysisSchema.parse_llm_json(payload)
        assert analysis.customer_name == "Omar"
        assert analysis.intent_score == 80


async def test_analyze_node_accepts_include_raw_parsed_result(db):
    session_id = str(uuid.uuid4())
    analyzer = _StructuredAnalyzer(
        {
            "raw": AIMessage(content=""),
            "parsed": SAMPLE_ANALYSIS,
            "parsing_error": None,
        }
    )
    state = {
        "messages": [HumanMessage(content="اريد مطبخ مودرن ببغداد")],
        "reply": "هلا بيك",
        "channel": "web",
    }
    config = {
        "configurable": {
            "settings": get_settings(),
            "analyzer_model": analyzer,
            "lead_repo": ScopedLeadRepo(db, session_id),
            "showroom_repo": ReadOnlyShowroomRepo(db),
        }
    }

    result = await analyze_and_score_lead(state, config)

    assert result["lead_profile"]["customer_name"] == "Omar"
    assert result["lead_profile"]["city"] == "Baghdad"
    assert result["lead_profile"]["intent_score"] == 80


async def test_analyze_node_falls_back_to_fenced_raw_content(db):
    session_id = str(uuid.uuid4())
    fenced = f"```json\n{RAW_JSON}\n```"
    analyzer = _StructuredAnalyzer(
        {
            "raw": AIMessage(content=fenced),
            "parsed": None,
            "parsing_error": ValueError("Invalid JSON: expected value at line 1 column 1"),
        }
    )
    state = {
        "messages": [
            HumanMessage(content="اريد مطبخ مودرن 20 متر ببغداد ورقمي 07501112233"),
            AIMessage(content="هلا بيك، تحب نرتبلك موعد؟"),
        ],
        "reply": "هلا بيك، تحب نرتبلك موعد؟",
        "channel": "web",
    }
    config = {
        "configurable": {
            "settings": get_settings(),
            "analyzer_model": analyzer,
            "lead_repo": ScopedLeadRepo(db, session_id),
            "showroom_repo": ReadOnlyShowroomRepo(db),
        }
    }

    result = await analyze_and_score_lead(state, config)

    assert analyzer.kwargs == {"method": "function_calling", "include_raw": True}
    assert result["lead_profile"]["customer_name"] == "Omar"
    assert result["lead_profile"]["city"] == "Baghdad"
    assert result["lead_profile"]["intent_score"] == 80
    assert result["lead_profile"]["status"] == "hot"
    assert result["reply"] == "هلا بيك، تحب نرتبلك موعد؟"
