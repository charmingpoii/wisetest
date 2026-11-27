"""Report observed coverage, without treating generated scenes as source requirements."""
import hashlib


def quality_report(state):
    source = state.source_content or state.supplement or ''
    matrix = []
    for index, scene in enumerate(state.scenes):
        text = scene.get('scene', '') if isinstance(scene, dict) else str(scene)
        cases = [position for position, case in enumerate(state.final_cases) if case.get('scene_index') == index]
        review = state.reviews.get(index)
        checks = (review.coverage_checks + review.methodology_checks + review.skill_checks) if review else []
        matrix.append({
            'scene_index': index, 'scene': text, 'case_indices': cases,
            'source_quote': text if text and text in source else None,
            'review_status': 'passed' if review and review.passed else 'needs_review',
            'missing_items': review.missing_required_items if review else [],
            'checks': [check.model_dump(mode='json') for check in checks],
            'questions': [issue.description for issue in review.issues if issue.type in {'hallucination', 'missing_key_point', 'review_unavailable'}] if review else [],
        })
    requirements = []
    final_positions = {id(case): i for i, case in enumerate(state.final_cases)}
    for requirement in state.requirements:
        evidence = set()
        for scene_index, review in state.reviews.items():
            if not review.passed:
                continue
            for check in review.requirement_checks:
                if check.requirement_id != requirement['id'] or not check.covered:
                    continue
                for index in check.evidence_case_indices:
                    cases = state.cases.get(scene_index, [])
                    if 0 <= index < len(cases) and id(cases[index]) in final_positions:
                        evidence.add(final_positions[id(cases[index])])
        requirements.append({**requirement, 'case_indices': sorted(evidence),
                             'coverage_status': 'context' if requirement['kind'] == 'context' else 'covered' if evidence else 'needs_review'})
    required = [item for item in requirements if item['kind'] != 'context']
    return {
        'requirements': requirements,
        'requirement_count': len(required),
        'covered_requirement_count': sum(item['coverage_status'] == 'covered' for item in required),
        'requirement_diagnostics': state.requirement_diagnostics,
        'source_sha256': hashlib.sha256(source.encode()).hexdigest() if source else None,
        'matrix': matrix,
        'scene_count': len(matrix),
        'covered_scene_count': sum(bool(row['case_indices']) for row in matrix),
        'review_passed_scene_count': sum(row['review_status'] == 'passed' for row in matrix),
        'human_review_status': 'pending',
        'scope': 'source_requirements_and_scenes' if requirements else 'parsed_scenes_only',
    }
