from app.agents.state import ReviewReport, TestCaseGenerationState
from app.agents.state import RequirementCheck
from app.services.generation_quality import quality_report


def test_quality_matrix_does_not_invent_sources_or_coverage():
    state = TestCaseGenerationState(outline_id=1, source_content='Login is required.',
                                    scenes=[{'scene': 'Login is required.'}, {'scene': 'Unstated limit'}],
                                    final_cases=[{'scene_index': 0}],
                                    reviews={0: ReviewReport(scene_index=0, passed=True)})
    report = quality_report(state)
    assert report['covered_scene_count'] == 1
    assert report['review_passed_scene_count'] == 1
    assert report['matrix'][0]['source_quote'] == 'Login is required.'
    assert report['matrix'][1]['source_quote'] is None
    assert report['matrix'][1]['review_status'] == 'needs_review'
    assert report['human_review_status'] == 'pending'


def test_requirement_evidence_removed_by_dedup_is_a_gap():
    kept, removed = {'scene_index': 0}, {'scene_index': 0}
    state = TestCaseGenerationState(outline_id=1, scenes=[{'scene': 'lock'}],
        requirements=[{'id': 'R1', 'kind': 'requirement', 'scene_indices': [0]}],
        cases={0: [kept, removed]}, final_cases=[kept],
        reviews={0: ReviewReport(scene_index=0, passed=True, requirement_checks=[
            RequirementCheck(requirement_id='R1', covered=True, evidence_case_indices=[1])])})
    state.final_cases = [state.cases[0][0]]
    report = quality_report(state)
    assert report['requirement_count'] == 1
    assert report['covered_requirement_count'] == 0
    state.reviews[0].requirement_checks[0].evidence_case_indices = [0]
    assert quality_report(state)['covered_requirement_count'] == 1


def test_failed_review_cannot_credit_requirement_coverage():
    case = {'scene_index': 0}
    state = TestCaseGenerationState(outline_id=1, scenes=[{}], cases={0: [case]}, final_cases=[case],
        requirements=[{'id': 'R1', 'kind': 'requirement'}],
        reviews={0: ReviewReport(scene_index=0, passed=False, requirement_checks=[
            RequirementCheck(requirement_id='R1', covered=True, evidence_case_indices=[0])])})
    assert quality_report(state)['covered_requirement_count'] == 0
