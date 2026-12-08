import json
import re
import sys
from pathlib import Path

import ctranslate2
import sentencepiece


LANGUAGES = {"zh-ko": ("__zh__", "__ko__"), "ko-zh": ("__ko__", "__zh__")}
MAX_TEXT_LENGTH = 600

# Protect emoji clusters, including regional flags, keycaps, tones and ZWJ joins.
EMOJI_ATOM = (
    r"(?:[0-9#*]\ufe0f?\u20e3|[\U0001f1e6-\U0001f1ff]{1,2}|"
    r"[\u00a9\u00ae\u203c\u2049\u2122\u2139\u2194-\u2199\u21a9-\u21aa"
    r"\u231a-\u231b\u2328\u23cf\u23e9-\u23fa\u24c2\u25aa-\u25ab\u25b6\u25c0"
    r"\u25fb-\u25fe\u2600-\u27bf\u2934-\u2935\u2b05-\u2b07\u2b1b-\u2b1c"
    r"\u2b50\u2b55\u3030\u303d\u3297\u3299\U0001f000-\U0001faff]"
    r"[\ufe0e\ufe0f]?[\U0001f3fb-\U0001f3ff]?(?:[\U000e0020-\U000e007e]+\U000e007f)?)"
)
PRESERVE = re.compile(rf"({EMOJI_ATOM}(?:\u200d{EMOJI_ATOM})*|\r\n|[\r\n])")


def translate(translator, tokenizer, text, direction):
    source, target = LANGUAGES[direction]
    parts = PRESERVE.split(text)
    work = []
    tokens = []
    for index in range(0, len(parts), 2):
        part = parts[index]
        content = part.strip()
        if not any(character.isalnum() for character in content):
            continue
        start = len(part) - len(part.lstrip())
        end = len(part.rstrip())
        work.append((index, part[:start], part[end:]))
        tokens.append([source, *tokenizer.encode(content, out_type=str), "</s>"])
    if not tokens:
        return text

    results = translator.translate_batch(
        tokens,
        target_prefix=[[target] for _ in tokens],
        beam_size=2,
        max_batch_size=4,
        max_input_length=720,
        max_decoding_length=480,
    )
    for (index, leading, trailing), result in zip(work, results, strict=True):
        pieces = result.hypotheses[0]
        if pieces and pieces[0] == target:
            pieces = pieces[1:]
        output = tokenizer.decode(pieces)
        if not output:
            raise ValueError("Empty model output")
        parts[index] = f"{leading}{output}{trailing}"
    return "".join(parts)


def run():
    model = Path(__file__).resolve().parent / "model"
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(model / "sentencepiece.bpe.model"))
    translator = ctranslate2.Translator(str(model), device="cpu", compute_type="int8", intra_threads=2)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            text = request["text"]
            direction = request["direction"]
            if not isinstance(text, str) or len(text) > MAX_TEXT_LENGTH or direction not in LANGUAGES:
                raise ValueError("Invalid request")
            response = {"text": translate(translator, tokenizer, text, direction)}
        except Exception:
            response = {"error": "translation_failed"}
        print(json.dumps(response), flush=True)


if __name__ == "__main__":
    run()
