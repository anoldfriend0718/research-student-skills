#!/usr/bin/env python3
"""Build standalone XLSX review and citation-matching workbooks."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from claim_review import K

AUTHOR_HEADERS = [
    "claim ID", K["section"], K["claim"], K["core"], K["auto_need"], K["auto_intent"],
    "证据角色需求，简写", K["no_reason"], K["action"], K["manual_need"],
    K["manual_intent"], K["edited"], K["note"],
]
AUTHOR_WIDTHS = [12, 23, 64, 48, 20, 32, 38, 42, 14, 24, 32, 56, 38]
EDITABLE = frozenset(K[k] for k in ("action", "manual_need", "manual_intent", "edited", "note"))


def write_table(sheet, headers, rows, widths=None, editable=()):
    widths = widths or [max(16, min(45, len(header) * 2 + 8)) for header in headers]
    for col, (header, width) in enumerate(zip(headers, widths), 1):
        cell = sheet.cell(1, col, header)
        color = "20705B" if header in editable else "17365D"
        cell.fill = PatternFill("solid", fgColor=color)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        sheet.column_dimensions[cell.column_letter].width = width
    sheet.row_dimensions[1].height = 30
    for row_num, row in enumerate(rows, 2):
        for col, header in enumerate(headers, 1):
            value = row.get(header)
            if isinstance(value, (dict, list)):
                value = json.dumps(value, ensure_ascii=False)
            cell = sheet.cell(row_num, col, value)
            if isinstance(value, str):
                cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
                # Manuscript excerpts can start with "=". Keep them as text.
                cell.data_type = "s"
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    sheet.auto_filter.ref = sheet.dimensions
    sheet.freeze_panes = "A2"
    sheet.sheet_view.showGridLines = False


def add_choices(sheet, headers, header, choices):
    if sheet.max_row < 2 or header not in headers:
        return
    col = get_column_letter(headers.index(header) + 1)
    validation = DataValidation(type="list", formula1=f'"{",".join(choices)}"', allow_blank=True)
    validation.showErrorMessage = True
    validation.errorTitle = "请选择列表中的值"
    sheet.add_data_validation(validation)
    validation.add(f"{col}2:{col}{sheet.max_row}")


def union_headers(rows):
    return list(dict.fromkeys(key for row in rows for key in row))


def metrics(audit):
    return [{"项目": key, "值": value} for key, value in audit.get("counts", {}).items()]


def build_review(wb, rows, audit):
    summary = wb.active
    summary.title = "审阅摘要"
    profile = audit.get("domain_profile", {})
    fields = metrics(audit) + [
        {"项目": "主要领域", "值": "; ".join(profile.get("detected_primary_domains", []))},
        {"项目": "作者须确认", "值": "编辑作者审查表。仅明确选择“是”或“仅背景引用”的行进入匹配。"},
    ]
    write_table(summary, ["项目", "值"], fields, [34, 90])
    author = wb.create_sheet("作者审查表")
    write_table(author, AUTHOR_HEADERS, rows, AUTHOR_WIDTHS, EDITABLE)
    add_choices(author, AUTHOR_HEADERS, K["action"], ["保留", "删除", "修改", "合并", "拆分", "补充", "暂缓"])
    add_choices(author, AUTHOR_HEADERS, K["manual_need"], ["是", "否", "仅背景引用", "暂不确定"])
    diagnostics = wb.create_sheet("自动诊断表")
    diagnostic_headers = union_headers(rows) or AUTHOR_HEADERS
    write_table(diagnostics, diagnostic_headers, rows)
    instructions = [
        {"字段": K["action"], "说明": "选择保留、删除或其他审查动作。删除项跳过匹配。"},
        {"字段": K["manual_need"], "说明": "作者确认后方可匹配，空白为待确认。"},
        {"字段": K["manual_intent"], "说明": "需要调整自动识别的引用意图时填写。"},
        {"字段": K["edited"], "说明": "填写后以修改文本检索，保留原文供追溯。"},
    ]
    write_table(wb.create_sheet("字段说明"), ["字段", "说明"], instructions, [32, 90])


def build_match(wb, rows, audit):
    summary = wb.active
    summary.title = "核查摘要"
    fields = metrics(audit) + [
        {"项目": "候选等级", "值": "自动等级须核对原文证据，确认后再插入文献。"},
        {"项目": "核查提醒", "值": "\n".join(audit.get("warnings", []))},
    ]
    write_table(summary, ["项目", "值"], fields, [34, 90])
    headers = union_headers(rows) or ["claim ID", "推荐文献", "自动支持等级", "人工确认等级"]
    sheet = wb.create_sheet("引用匹配表")
    write_table(sheet, headers, rows, editable={"审核状态", "人工确认等级"})
    add_choices(sheet, headers, "审核状态", ["待确认", "通过", "修改", "不采用"])
    add_choices(sheet, headers, "人工确认等级", ["待确认", "强支持", "部分支持", "背景支持", "不支持/不匹配", "仅元数据候选"])
    claims = audit.get("claims", [])
    write_table(wb.create_sheet("claim清单"), union_headers(claims) or ["claim_id"], claims)
    fields = [
        {"支持等级": "强支持", "核查要点": "原文覆盖论断所需证据角色，且研究对象、条件、结论方向一致。"},
        {"支持等级": "部分支持", "核查要点": "明确文献提供的部分证据及未覆盖的条件。"},
        {"支持等级": "背景支持", "核查要点": "仅用于支撑领域背景。"},
        {"支持等级": "仅元数据候选", "核查要点": "取得并阅读正文后再作判断。"},
        {"支持等级": "不支持/不匹配", "核查要点": "核对对象、机理、数据或工况差异。"},
    ]
    write_table(wb.create_sheet("判定规则"), ["支持等级", "核查要点"], fields, [26, 92])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("review", "match"))
    parser.add_argument("--input", type=Path, required=True, help="Rows JSON produced by Stage A or Stage B")
    parser.add_argument("--audit", type=Path, required=True, help="Audit JSON produced by the same stage")
    parser.add_argument("--output", type=Path, required=True, help="New .xlsx path")
    args = parser.parse_args()
    rows = json.loads(args.input.read_text(encoding="utf-8-sig"))
    audit = json.loads(args.audit.read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        parser.error("--input must be a JSON array of row objects")
    if not isinstance(audit, dict):
        parser.error("--audit must be a JSON object")
    if args.output.suffix.lower() != ".xlsx" or args.output.exists():
        parser.error("--output must be a new .xlsx file")
    workbook = Workbook()
    if args.mode == "review":
        build_review(workbook, rows, audit)
    else:
        build_match(workbook, rows, audit)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as output:
        workbook.save(output)


if __name__ == "__main__":
    main()
