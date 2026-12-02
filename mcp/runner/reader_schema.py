"""The authoring contract shared by the MCP declaration and the offline reader."""


def obj(properties, required):
    return {"type": "object", "additionalProperties": False,
            "properties": properties, "required": required}


def line(limit):
    return {"type": "string", "minLength": 1, "maxLength": limit, "pattern": r"\S"}


def items(schema, limit):
    return {"type": "array", "minItems": 1, "maxItems": limit, "items": schema}


SOURCE = obj({"experiment_id": {"type": "string", "pattern": "^exp-[0-9a-f]{32}$"},
              "report_id": {"type": "string", "pattern": "^report-[0-9a-f]{32}$"}},
             ["experiment_id", "report_id"])
SOURCES = items(SOURCE, 12)
SERIES = obj({"key": line(100), "label": line(36)}, ["key", "label"])
ROW = obj({"label": line(48), "where": {"type": "object", "minProperties": 1,
          "maxProperties": 6, "additionalProperties": line(120)}}, ["label", "where"])
COMPARISON = obj({"artifact_id": line(120), "value_column": line(100),
                  "series_column": line(100), "series": items(SERIES, 4), "rows": items(ROW, 6),
                  "unit": line(28), "caption": line(160)},
                 ["artifact_id", "value_column", "series_column", "series", "rows", "unit", "caption"])
SECTION = obj({"heading": line(80), "text": line(650), "evidence_ids": items(line(120), 12),
               "figure": obj({"id": line(120), "caption": line(240)}, ["id", "caption"]),
               "comparison": COMPARISON}, ["heading", "text", "evidence_ids"])
SECTION["not"] = {"required": ["figure", "comparison"]}
BRIEF = obj({"title": line(100), "question": line(240), "tldr": line(300),
             "method": line(500), "sections": items(SECTION, 12), "limits": line(360),
             "next_step": line(300),
             "period": obj({"start": line(40), "end": line(40)}, ["start", "end"])},
            ["title", "question", "tldr", "method", "sections", "limits"])
