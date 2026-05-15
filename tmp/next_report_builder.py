# -*- coding: utf-8 -*-
from pathlib import Path
from copy import deepcopy

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Cm


BASE = Path("C:/Users/audtp/OneDrive/Desktop/고대NEXT")
TEMPLATE = BASE / "2026_NEXT_Contest_보고서.docx"
OUTPUT = BASE / "NEXT Contest 보고서_명세현_MaskOn.docx"
FALLBACK_OUTPUT = BASE / "NEXT Contest 보고서_명세현_MaskOn.generated.docx"

FONT = "맑은 고딕"


def set_run_font(run, size=10, bold=False):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), FONT)
    rfonts.set(qn("w:ascii"), FONT)
    rfonts.set(qn("w:hAnsi"), FONT)


def format_paragraph(p, size=10, align=None, before=0, after=0):
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    if align is not None:
        p.alignment = align
    for run in p.runs:
        set_run_font(run, size=size, bold=run.bold)


def clear_cell(cell):
    for paragraph in cell.paragraphs:
        paragraph._element.getparent().remove(paragraph._element)
    for table in cell.tables:
        table._element.getparent().remove(table._element)
    p = cell._tc.add_p()
    return cell.paragraphs[0]


def add_para(cell, text="", bold=False, size=10, before=0, after=2, align=None):
    p = cell.add_paragraph()
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.space_after = Pt(after)
    if align is not None:
        p.alignment = align
    if text:
        run = p.add_run(text)
        set_run_font(run, size=size, bold=bold)
    return p


def set_cell_text(cell, text, bold=False, size=10, align=None):
    p = clear_cell(cell)
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    if align is not None:
        p.alignment = align
    run = p.add_run(text)
    set_run_font(run, size=size, bold=bold)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER


def shade_cell(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_width(cell, width_cm):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.append(tc_w)
    tc_w.set(qn("w:w"), str(int(width_cm * 567)))
    tc_w.set(qn("w:type"), "dxa")


def format_table(table, header_fill="EAF3F8", body_size=9.5):
    for ri, row in enumerate(table.rows):
        for cell in row.cells:
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if ri == 0:
                shade_cell(cell, header_fill)
            for p in cell.paragraphs:
                format_paragraph(p, size=body_size, before=0, after=0)
                if ri == 0:
                    for run in p.runs:
                        run.bold = True
                        set_run_font(run, size=body_size, bold=True)


def add_nested_table(cell, headers, rows, widths=None, size=9.4):
    table = cell.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    hdr_cells = table.rows[0].cells
    for i, header in enumerate(headers):
        set_cell_text(hdr_cells[i], header, bold=True, size=size, align=WD_ALIGN_PARAGRAPH.CENTER)
        if widths:
            set_cell_width(hdr_cells[i], widths[i])
    for row_data in rows:
        row_cells = table.add_row().cells
        for i, value in enumerate(row_data):
            set_cell_text(row_cells[i], value, size=size)
            if widths:
                set_cell_width(row_cells[i], widths[i])
    format_table(table, body_size=size)
    add_para(cell, "", size=size, after=0)
    return table


def insert_page_break_before_table(table):
    p = OxmlElement("w:p")
    r = OxmlElement("w:r")
    br = OxmlElement("w:br")
    br.set(qn("w:type"), "page")
    r.append(br)
    p.append(r)
    table._tbl.addprevious(p)


def normalize_document(doc):
    styles = doc.styles
    for style_name in ("Normal", "Body Text"):
        if style_name in styles:
            style = styles[style_name]
            style.font.name = FONT
            style.font.size = Pt(10)
            style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    for section in doc.sections:
        section.top_margin = Cm(1.6)
        section.bottom_margin = Cm(1.6)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)
    for p in doc.paragraphs:
        format_paragraph(p, size=10, before=0, after=0)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                for p in cell.paragraphs:
                    format_paragraph(p, size=10, before=0, after=0)


def fill_report():
    doc = Document(str(TEMPLATE))
    normalize_document(doc)

    title = doc.paragraphs[0]
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in title.runs:
        set_run_font(run, size=14, bold=True)

    info = doc.tables[0]
    set_cell_text(info.cell(1, 1), "□ 개인      ■ 팀", size=10)
    set_cell_text(info.cell(1, 3), "명세현", size=10)
    set_cell_text(info.cell(2, 1), "MaskOn", size=10)
    set_cell_text(info.cell(3, 1), "010-2130-9678", size=10)
    set_cell_text(info.cell(3, 3), "audtpgus12@korea.ac.kr", size=10)

    members = doc.tables[1]
    member_rows = [
        ("대표자", "2022320030", "컴퓨터학과", "명세현", "기획자 / 개발자"),
        ("팀 원1", "2022320121", "컴퓨터학과", "손지민", "개발자 / 디자이너"),
        ("팀 원2", "2022320032", "컴퓨터학과", "한채훈", "기획자 / 개발자"),
        ("팀 원3", "", "", "", ""),
        ("팀 원4", "", "", "", ""),
    ]
    for ri, row in enumerate(member_rows, start=1):
        for ci, value in enumerate(row):
            set_cell_text(members.cell(ri, ci), value, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)

    report = doc.tables[2]
    set_cell_text(report.cell(1, 1), "MaskOn / AI 페르소나 기반 얼굴 비노출 숏폼 SNS", bold=True, size=10)

    dev = report.cell(3, 0)
    clear_cell(dev)
    add_para(
        dev,
        "MaskOn은 얼굴 공개 부담 때문에 영상 창작을 주저하는 사용자가 생성형 AI 페르소나 마스크를 만들고, 이를 실시간 얼굴 추적 기반으로 착용해 사진·영상 촬영과 SNS 공유까지 이어갈 수 있게 하는 Android 모바일 MVP다. 현재 제출물은 생성-착용-촬영/녹화-게시-피드 상호작용의 핵심 루프 구현에 집중했다.",
        size=10,
        after=4,
    )
    add_para(dev, "기획 대비 구현 결과", bold=True, size=10, before=2, after=2)
    implemented = [
        "AI 마스크 생성: 카테고리 선택값을 프롬프트로 조합하고 Supabase Edge Function job을 통해 OpenAI GPT Image(gpt-image-2, medium) 정면 이미지를 생성한다.",
        "프로필 귀속 아이덴티티: 생성 이미지에서 MediaPipe landmark를 검출해 local face-patch bundle을 만들고, Supabase mask-bundles와 active_fixed_masks에 저장한다.",
        "실시간 착용/AR: Android maskon_core가 CameraX 분석 프레임, MediaPipe FaceLandmarker, Filament face-patch-only renderer를 연결한다.",
        "촬영·녹화·게시: try-on, 사진 합성 저장, CameraX VideoCapture+GLES compositor 녹화, 게시 작성·피드·댓글·팔로우 흐름을 연결했다.",
        "안전/운영 기반: Supabase RLS, post_reports, active mask validation, 녹화 privacy cover, QA verifier를 구축했다.",
        "MVP 이후 확장: 챌린지, 관리자 도구, 결제/광고, 웹/PC 대응은 향후 범위로 분리했다.",
    ]
    for item in implemented:
        add_para(dev, "· " + item, size=9.4, after=1)
    add_para(dev, "기술 구조와 도전적 시도", bold=True, size=10, before=2, after=2)
    tech_bullets = [
        "Flutter/Dart root 앱은 인증, 라우팅, 상태 관리, 피드·게시·마스크 생성 화면을 담당하고, 네이티브 런타임은 package/maskon_core로 분리했다.",
        "생성 요청은 Supabase Edge Function의 비동기 job으로 처리되며, 결과 이미지는 local bundle과 Supabase storage/record로 이어진다.",
        "Android/Kotlin 런타임은 CameraX Preview/ImageAnalysis/VideoCapture, MediaPipe FaceLandmarker, Filament PlatformView, GLES compositor를 결합한다.",
        "MVP는 full GLB/Tripo 대신 face-patch-only 방식을 채택했다. 이는 모바일 패키지 크기와 실시간 안정성을 우선한 선택이며, blendshape/headpose 스트림과 multiview provider는 향후 고도화 범위다.",
    ]
    for item in tech_bullets:
        add_para(dev, "· " + item, size=9.6, after=1)
    add_para(dev, "검증 결과", bold=True, size=10, before=2, after=2)
    verification = [
        "정적 계약: python scripts/qa_static_checks.py --strict 실행 결과 7개 항목 PASS.",
        "Flutter 테스트: qa_static_scaffolding, gemini_front_mask_client, local_mask_library, active_mask_creation_service 40개 test 통과.",
        "Android JVM: android/.\\gradlew.bat :maskon_core:testDebugUnitTest 결과 8개 suite, 51개 test, failure/error/skipped 0.",
        "APK/asset: flutter build apk --debug 성공, verify_apk_face_patch_assets.py로 template face-patch asset 확인.",
    ]
    for item in verification:
        add_para(dev, "· " + item, size=9.4, after=1)

    ux = report.cell(5, 0)
    clear_cell(ux)
    add_para(
        ux,
        "UX는 ‘얼굴을 가리는 익명성’보다 ‘기억되는 새 페르소나’를 만드는 데 초점을 둔다. 사용자는 복잡한 3D 도구 없이 취향 선택, 생성, 착용, 촬영, 업로드를 앱 안에서 순서대로 완료한다.",
        size=10,
        after=4,
    )
    add_para(ux, "사용자 흐름과 설계 의도", bold=True, size=10, before=2, after=2)
    ux_lines = [
        "온보딩: active mask가 없는 사용자는 메인 진입 전에 필수 마스크 생성 흐름을 완료해 얼굴 비노출을 서비스 기본값으로 경험한다.",
        "마스크 선택: 취향 카테고리를 카드, 아이콘, 색상 swatch, 한국어 라벨로 제시해 프롬프트 작성 부담을 낮춘다.",
        "생성 대기: 진행률, 상태 문구, animated dots, 실패 후 재시도/재개 흐름으로 AI 생성 시간을 예측 가능하게 만든다.",
        "스튜디오/카메라: 하단 내비게이션 중앙 진입, 4:5 카메라 프리뷰, 권한 안내, 카메라 전환, 녹화 상태를 제공한다.",
        "게시/피드: 촬영 결과는 게시 작성, 피드, 댓글, 팔로우, 프로필 흐름과 연결되어 비노출 상태의 정체성과 상호작용을 축적한다.",
        "프라이버시: 마스크 착용을 기본 전제로 두고, 녹화 중 렌더 가능한 face patch가 없을 때 privacy cover를 적용한다.",
    ]
    for item in ux_lines:
        add_para(ux, "· " + item, size=9.5, after=1)
    add_para(ux, "디자인 및 접근성 고려", bold=True, size=10, before=2, after=2)
    ux_bullets = [
        "앱 UI는 Noto Sans KR 기반 타이포그래피, 밝은 surface, pink/cyan/violet 포인트 컬러, 공통 카드·버튼·하단 내비게이션으로 일관성을 유지한다.",
        "카메라 화면은 SafeArea, Stack, AspectRatio, 스크롤 가능한 리스트/컬럼을 사용해 Android 모바일 사용 환경을 우선한다.",
        "현재 제품은 PC/웹 범용 반응형보다 Android 카메라 경험에 최적화되어 있으며, 웹/PC 확장은 향후 적용 범위로 남긴다.",
    ]
    for item in ux_bullets:
        add_para(ux, "· " + item, size=9.8, after=1)

    copyright_table = doc.tables[3]
    insert_page_break_before_table(copyright_table)
    cr = copyright_table.cell(1, 0)
    clear_cell(cr)
    add_para(cr, "오픈소스 모듈 및 외부 서비스", bold=True, size=10, after=2)
    copyright_lines = [
        "Flutter/Dart SDK 및 공식 플러그인(camera, video_player, image_picker, path_provider, permission_handler 등): 앱 UI, 카메라·미디어·권한 처리. 각 패키지 LICENSE 기준(BSD/MIT 계열).",
        "provider, go_router, dio, cached_network_image, flutter_dotenv, uuid, intl, crypto, shimmer, video_thumbnail: 상태 관리, 라우팅, 네트워킹, 캐시, 환경값, 식별자, 현지화, 해시, UI 효과, 썸네일. 각 패키지 LICENSE 기준(MIT/BSD 계열).",
        "supabase_flutter / Supabase: 인증, Postgres, Storage, Edge Function, generation job 처리. 라이브러리 MIT 및 Supabase 서비스 약관.",
        "AndroidX CameraX: Android preview, image analysis, video recording. Apache License 2.0.",
        "Google MediaPipe Tasks Vision / face_landmarker.task: 얼굴 랜드마크 검출, front image bundle bake, live face tracking. Google MediaPipe/모델 고지 기준.",
        "Google Filament: Android native face-patch 렌더링과 material 처리. Apache License 2.0.",
        "OpenAI GPT Image API: 사용자 선택값 기반 front mask image 생성. OpenAI API 및 서비스 약관.",
        "Google Fonts(Noto Sans KR, Space Grotesk), Flutter Material/Cupertino Icons: 앱 타이포그래피와 아이콘. SIL Open Font License 1.1 및 각 SDK 라이선스.",
    ]
    for item in copyright_lines:
        add_para(cr, "· " + item, size=9.0, after=1)
    add_para(cr, "저작권 자료", bold=True, size=10, before=2, after=2)
    source_lines = [
        "보고서 본문, 서비스 기획, UI 설계, Flutter/Kotlin/Supabase 구현 코드는 팀 MaskOn이 작성 및 구현했다.",
        "최종 보고서 DOCX에는 외부 사진·음악·영상 자료와 생성형 AI 샘플 이미지를 별도로 삽입하지 않았다.",
        "MaskOn 앱 로고 및 브랜드 asset은 프로젝트 asset으로 사용했다. 원본 제작 파일/도구 확인은 빌드 노트 TODO로 분리했다.",
        "보고서 문서 자체는 제출 조건에 맞춰 맑은 고딕 10pt, 행간 1.0으로 작성했다.",
    ]
    for item in source_lines:
        add_para(cr, "· " + item, size=9.0, after=1)

    normalize_document(doc)
    # Re-apply compact sizes in nested tables after global normalization.
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for nested in cell.tables:
                    format_table(nested, body_size=8.7)

    try:
        doc.save(str(OUTPUT))
        print(str(OUTPUT))
    except PermissionError:
        doc.save(str(FALLBACK_OUTPUT))
        print(str(FALLBACK_OUTPUT))


if __name__ == "__main__":
    fill_report()
