"""Write the exact input each decision model gets for a few example ids, to results*/examples.md.

  TVF_DATASET=ragtruth uv run python src/show_examples.py rt14131 rt2249
"""
import json
import sys

from transformers import AutoTokenizer

from common import CRITERIA, QUESTION, RESULTS, load_inputs
from score_api import MODELS as API_MODELS
from score_api import body
from score_local import qwen_prompt


def tinyjev_prompt(state, cue=" - correct?", opt="<opt>"):
    # same layout as modeling_tiny_jev.encode (the model reads a hidden state at each <opt> marker)
    opts = "".join(f"{o}{cue}{opt}\n" for o in ["no", "yes"])
    return f"<state>\n{state}\n</state>\n<question>\n{QUESTION}\n</question>\n<options>\n{opts}</options>"


def main(ids):
    rows = load_inputs()
    tok = AutoTokenizer.from_pretrained("Qwen/Qwen3-1.7B")
    out = ["# Example inputs, exactly as each decision model receives them\n",
           f"The question is the same for every model:\n\n> {QUESTION}\n",
           f"API criteria: `true` = {CRITERIA['true']!r}; `false` = {CRITERIA['false']!r}\n"]
    for i in ids:
        r = rows[i]
        out.append(f"\n---\n\n## {i}: {r['domain']} response from {r.get('generator', '?')} "
                   f"- label: {'HALLUCINATED (1)' if r['label'] else 'CLEAN (0)'}\n")
        if r.get("spans"):
            for s in r["spans"]:
                out.append(f"Annotated span ({s['type']}): \"{s['text']}\"  \n> annotator note: {s['note'].strip()}\n")
        out.append("### The state (identical for all models)\n\n```text\n" + r["input"] + "\n```\n")
        out.append("### Qwen3-1.7B / Qwen3-4B: chat prompt, score = P(Yes)/(P(Yes)+P(No)) at the next token\n\n"
                   "```text\n" + qwen_prompt(tok, "<the state above>") + "\n```\n")
        out.append("### Tiny-Jev-1.7B: `noul` question (no text generation; head reads the two <opt> markers)\n\n"
                   "```text\n" + tinyjev_prompt("<the state above>") + "\n```\n")
        b = body(API_MODELS["jev-1.14"]["slug"], "<the state above>")
        out.append("### Jev 1.14 and GPT-6 Luna Decisions: POST https://openrouter.ai/api/alpha/decisions\n\n"
                   "```json\n" + json.dumps(b, indent=2) + "\n```\n"
                   f"(GPT-6 Luna uses the same body with `\"model\": \"{API_MODELS['gpt-6-luna-decisions']['slug']}\"`.) "
                   "Response: `answers.has_failure.noul` = probability of a hallucination.\n")
    path = RESULTS / "examples.md"
    path.write_text("\n".join(out))
    print(path)


if __name__ == "__main__":
    main(sys.argv[1:])
