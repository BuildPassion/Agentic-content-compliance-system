"""Unit tests for individual components."""
import sys
sys.path.insert(0, '.')

def test_extraction():
    print("=" * 50)
    print("TEST: Asset Extraction")
    print("=" * 50)
    from tools.extraction import extract_asset
    result = extract_asset('./data/assets/sample_asset.pdf')
    print(f"  Asset ID: {result.metadata.asset_id}")
    print(f"  Total pages: {result.metadata.total_pages}")
    print(f"  File format: {result.metadata.file_format}")
    for page in result.pages:
        print(f"  Page {page.page_index}: strategy={page.extraction_strategy}, text_len={len(page.raw_text)}, ocr_blocks={len(page.ocr_blocks)}")
    print(f"  Errors: {result.errors}")
    assert result.metadata.total_pages == 1
    assert len(result.pages) == 1
    assert result.pages[0].extraction_strategy == "pending_vision"
    assert len(result.pages[0].ocr_blocks) > 0
    print("  PASSED\n")
    return result


def test_reference_search():
    print("=" * 50)
    print("TEST: Reference Search")
    print("=" * 50)
    from tools.reference_search import search_reference_impl
    result = search_reference_impl(
        'sample_reference.pdf',
        ['weight reduction', 'efficacy', 'safety']
    )
    print(f"  Total matches: {result.total_matches}")
    print(f"  Pages with matches: {result.pages_with_matches}")
    assert result.total_matches > 0
    assert len(result.pages_with_matches) > 0
    print("  PASSED\n")
    return result


def test_reference_resolver():
    print("=" * 50)
    print("TEST: Reference Resolver")
    print("=" * 50)
    from tools.reference_resolver import list_reference_files, resolve_reference_impl
    files = list_reference_files()
    print(f"  Available references: {len(files)}")
    for f in files:
        print(f"    - {f}")

    resolved = resolve_reference_impl('sample_reference', files)
    print(f"  Resolve 'sample_reference': {resolved.resolved_file_name}")
    print(f"    method={resolved.resolution_method}, confidence={resolved.confidence:.2f}")
    assert resolved.confidence > 0.5, f"Expected confidence > 0.5, got {resolved.confidence}"

    resolved2 = resolve_reference_impl(
        'sample_reference.pdf', files
    )
    print(f"  Resolve exact name: {resolved2.resolved_file_name}")
    print(f"    method={resolved2.resolution_method}, confidence={resolved2.confidence:.2f}")
    assert resolved2.confidence == 1.0
    print("  PASSED\n")


def test_progress():
    print("=" * 50)
    print("TEST: Progress Save/Load")
    print("=" * 50)
    from tools.progress import save_progress_impl, load_progress_impl
    path = save_progress_impl('test-job', 'extraction_complete', {'pages': 1, 'blocks': 5})
    print(f"  Saved to: {path}")
    loaded = load_progress_impl('test-job')
    print(f"  Loaded: stage={loaded['stage']}, data={loaded['data']}")
    assert loaded['stage'] == 'extraction_complete'
    assert loaded['data']['pages'] == 1
    print("  PASSED\n")


def test_models():
    print("=" * 50)
    print("TEST: Pydantic Models")
    print("=" * 50)
    from models.content import ContentBlock, ContentBlockType
    from models.validation import ValidationResult, ValidationVerdict
    from models.job import ReviewJob, JobStatus

    block = ContentBlock(
        block_id="page1_block1",
        block_type=ContentBlockType.TEXT,
        content_verbatim="Test content",
        page_index=1,
    )
    print(f"  ContentBlock: {block.block_id}, type={block.block_type.value}")
    assert block.block_id == "page1_block1"

    vr = ValidationResult(
        block_id="page1_block1",
        content_component="Test content",
        content_type="text",
        page_index="1",
        explanation="Test explanation",
        result=ValidationVerdict.PASS,
        reviewed_against="test.pdf",
        information_from_source="test info",
        citations_from_source="test.pdf:quote",
    )
    print(f"  ValidationResult: {vr.block_id}, result={vr.result.value}")
    assert vr.result == ValidationVerdict.PASS

    job = ReviewJob(
        job_id="test-123",
        asset_file="test.pdf",
        status=JobStatus.EXTRACTING,
    )
    print(f"  ReviewJob: {job.job_id}, status={job.status.value}")
    assert job.status == JobStatus.EXTRACTING
    print("  PASSED\n")


if __name__ == "__main__":
    test_models()
    test_extraction()
    test_reference_search()
    test_reference_resolver()
    test_progress()
    print("=" * 50)
    print("ALL UNIT TESTS PASSED")
    print("=" * 50)
