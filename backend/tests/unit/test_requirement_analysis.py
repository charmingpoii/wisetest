from unittest.mock import MagicMock, patch

from app.agents.state import TestCaseGenerationState
from app.services.requirement_analysis import analyze_requirements, source_blocks
from app.agents.reviewer_agent import ReviewerAgent


def test_extraction_requires_exact_evidence_and_preserves_missed_source():
    source = '  Account locks after five failures; unlock after fifteen minutes.'
    state = TestCaseGenerationState(outline_id=1, source_content=source, scenes=[{'scene': 'lock'}])
    response = {'requirements': [
        {'source_block_id': 'S1', 'source_quote': 'Account locks after five failures;', 'requirement': 'Lock at five failures', 'scene_indices': [0, 999]},
        {'source_block_id': 'S1', 'source_quote': 'not in source', 'requirement': 'Invented rule'},
    ]}
    with patch('app.services.requirement_analysis.structured_llm') as model, patch('app.services.requirement_analysis.record_outline_llm_usage'):
        model.return_value.invoke.return_value = response
        analyze_requirements(state, MagicMock())
    assert state.requirements[0]['scene_indices'] == [0]
    assert len(state.requirements) == 2
    assert state.requirements[1]['analysis_status'] == 'needs_analysis'
    for item in state.requirements:
        assert source[item['start']:item['end']] == item['source_quote']
    assert state.requirement_diagnostics


def test_unmapped_requirement_creates_missing_scene():
    state = TestCaseGenerationState(outline_id=1, source_content='Unlock after fifteen minutes.', scenes=[])
    with patch('app.services.requirement_analysis.structured_llm') as model, patch('app.services.requirement_analysis.record_outline_llm_usage'):
        model.return_value.invoke.return_value = {'requirements': [
            {'source_block_id': 'S1', 'source_quote': 'Unlock after fifteen minutes.', 'requirement': 'Unlock after timeout', 'scene_indices': []},
        ]}
        analyze_requirements(state, MagicMock())
    assert state.requirements[0]['scene_indices'] == [0]
    assert state.total_scenes == 1
    assert state.scenes[0]['source_requirement_id'] == 'R1'


def test_source_offsets_and_review_json_mode_contract():
    source = '\n  first;\n second。'
    for block in source_blocks(source):
        assert source[block['start']:block['end']] == block['text']
    state = TestCaseGenerationState(outline_id=1)
    prompt = ReviewerAgent()._build_review_prompt(state, [])
    assert 'json' in prompt.lower()
    assert 'requirement_checks' in prompt


def test_partial_quote_does_not_hide_unanalysed_source():
    state = TestCaseGenerationState(outline_id=1, source_content='Allow login and reject disabled users.', scenes=[{'scene': 'login'}])
    with patch('app.services.requirement_analysis.structured_llm') as model, patch('app.services.requirement_analysis.record_outline_llm_usage'):
        model.return_value.invoke.return_value = {'requirements': [
            {'source_block_id': 'S1', 'source_quote': 'Allow login', 'requirement': 'Allow login', 'scene_indices': [0]},
        ]}
        analyze_requirements(state, MagicMock())
    assert state.requirements[1]['source_quote'] == ' and reject disabled users.'
    assert state.requirements[1]['analysis_status'] == 'needs_analysis'
