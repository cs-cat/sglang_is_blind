#!/usr/bin/env python3
"""Replay requests with per-request seed and automatic scoring.

Behavior:
- Load payload from `--body` (supports raw JSON or tshark hex dump).
- For i in 1..n: set top-level `seed` = i (if payload is JSON) and POST.
- Extract model text (choices[0].message.content or choices[0].text) and compare
  stripped output to the ground truth (default: "2 4").
- Write only `output/<i>.txt` files. Each file contains: model output, a line with
  `===`, then the score (1 or 0) and expected/actual metadata.

No other files are written.
"""
import argparse
import concurrent.futures
import json
import os
import string
import sys
import copy
from typing import Optional

import requests
try:
    from tqdm import tqdm
except Exception:
    def tqdm(it, **kwargs):
        return it


def load_json_from_file(path: str) -> Optional[dict]:
    """Try to decode file as JSON. Supports plain JSON or hex ascii (tshark http.file_data)."""
    data = open(path, "rb").read()
    # try plain utf-8
    try:
        text = data.decode("utf-8")
    except Exception:
        return None

    stripped = "".join(text.split())
    # if looks like hex, decode
    if len(stripped) > 0 and all(c in string.hexdigits for c in stripped) and len(stripped) % 2 == 0:
        try:
            decoded = bytes.fromhex(stripped)
            return json.loads(decoded.decode("utf-8"))
        except Exception:
            pass

    try:
        return json.loads(text)
    except Exception:
        return None


def read_raw_bytes(path: str) -> bytes:
    data = open(path, "rb").read()
    try:
        text = data.decode("utf-8")
    except Exception:
        return data
    stripped = "".join(text.split())
    if len(stripped) > 0 and all(c in string.hexdigits for c in stripped) and len(stripped) % 2 == 0:
        try:
            return bytes.fromhex(stripped)
        except Exception:
            return data
    return data


def extract_model_text(resp_json: dict) -> str:
    """Extract assistant text from common openai-compatible response shapes."""
    if not isinstance(resp_json, dict):
        return ""
    choices = resp_json.get("choices") or []
    if not choices:
        return ""
    c0 = choices[0]
    if isinstance(c0, dict):
        msg = c0.get("message")
        if isinstance(msg, dict):
            content = msg.get("content")
            if isinstance(content, str):
                return content.strip()
            if isinstance(content, dict):
                parts = content.get("parts") or content.get("text")
                if isinstance(parts, str):
                    return parts.strip()
                if isinstance(parts, list):
                    return "\n".join([p for p in parts if isinstance(p, str)]).strip()
        # fallback
        txt = c0.get("text") or c0.get("delta")
        if isinstance(txt, str):
            return txt.strip()
    return ""


def main():
    p = argparse.ArgumentParser(description="Replay requests with per-request seed and scoring")
    p.add_argument("--body", default="post_body.bin", help="extracted POST body file")
    p.add_argument("--url", default="http://127.0.0.1:30000/v1/chat/completions", help="target URL")
    p.add_argument("--model", default=None, help="model name")
    p.add_argument("--auth", default=None, help="Authorization header value (optional)")
    p.add_argument("-n", "--count", type=int, default=1, help="number of times to replay")
    p.add_argument("--timeout", type=int, default=120, help="request timeout seconds")
    p.add_argument("--outdir", default="output", help="directory to write output files")
    p.add_argument("--parallel", "-p", type=int, default=1, help="number of concurrent requests")
    p.add_argument("--ground", default="2 4", help="ground-truth string to compare against (strip both)")
    args = p.parse_args()
    if args.parallel is None or args.parallel < 1:
        args.parallel = 1

    if not os.path.exists(args.body):
        print("body file not found:", args.body, file=sys.stderr)
        sys.exit(2)

    headers = {"Content-Type": "application/json"}
    if args.auth:
        headers["Authorization"] = f"Bearer {args.auth}"

    # Load JSON payload if possible
    json_payload = load_json_from_file(args.body)
    raw_bytes = None
    if json_payload is None:
        raw_bytes = read_raw_bytes(args.body)

    os.makedirs(args.outdir, exist_ok=True)

    def process_request(i):
        resp = None
        try:
            if json_payload is not None:
                payload = copy.deepcopy(json_payload)
                if args.model:
                    payload["model"] = args.model
                # set seed and disable streaming for reproducibility
                try:
                    payload["seed"] = i
                except Exception:
                    pass
                try:
                    payload["stream"] = False
                    payload.pop("stream_options")
                except Exception:
                    pass
                try:
                    payload["max_tokens"] = 8192
                except Exception:
                    pass
                resp = requests.post(args.url, json=payload, headers=headers, timeout=args.timeout)
            else:
                # try decode raw bytes to JSON to insert seed
                tried_json = None
                try:
                    txt = raw_bytes.decode("utf-8")
                    tried_json = None
                    stripped = "".join(txt.split())
                    if len(stripped) > 0 and all(c in string.hexdigits for c in stripped) and len(stripped) % 2 == 0:
                        try:
                            decoded = bytes.fromhex(stripped)
                            tried_json = json.loads(decoded.decode("utf-8"))
                        except Exception:
                            tried_json = None
                    else:
                        try:
                            tried_json = json.loads(txt)
                        except Exception:
                            tried_json = None
                except Exception:
                    tried_json = None

                if tried_json is not None:
                    try:
                        tried_json["seed"] = i
                    except Exception:
                        pass
                    try:
                        tried_json["stream"] = False
                    except Exception:
                        pass
                    try:
                        tried_json["max_tokens"] = 8192
                    except Exception:
                        pass
                    resp = requests.post(args.url, json=tried_json, headers=headers, timeout=args.timeout)
                else:
                    # cannot set seed, send raw bytes
                    resp = requests.post(args.url, data=raw_bytes, headers=headers, timeout=args.timeout)
        except requests.RequestException as e:
            print(f"Request #{i} failed:", e, file=sys.stderr)
            outpath = os.path.join(args.outdir, f"{i}.txt")
            with open(outpath, "w", encoding="utf-8") as f:
                f.write("""
REQUEST_ERROR
===
0
""")
            return i, 0
        except Exception as e:
            print(f"Request #{i} processing failed:", e, file=sys.stderr)
            outpath = os.path.join(args.outdir, f"{i}.txt")
            try:
                with open(outpath, "w", encoding="utf-8") as f:
                    f.write("""
REQUEST_ERROR
===
0
""")
            except Exception:
                pass
            return i, 0

        # parse response
        model_out = ""
        try:
            data = resp.json()
            model_out = extract_model_text(data)
        except Exception:
            try:
                model_out = resp.text.strip()
            except Exception:
                model_out = ""

        actual = (model_out or "").strip()
        expected = (args.ground or "").strip()
        score = 1 if actual == expected else 0

        outpath = os.path.join(args.outdir, f"{i}.txt")
        try:
            with open(outpath, "w", encoding="utf-8") as f:
                f.write(actual)
                f.write("\n===\n")
                f.write(str(score))
                f.write("\n")
                f.write(f"expected={expected}\n")
                f.write(f"status={resp.status_code}\n")
            print(f"Wrote {outpath} (status {resp.status_code}, score={score})")
        except Exception as e:
            print(f"Failed to write {outpath}:", e, file=sys.stderr)
        return i, score

    total_score = 0
    if args.parallel <= 1:
        for i in tqdm(range(1, args.count + 1), desc="Requests", unit="req"):
            _, score = process_request(i)
            total_score += score
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel) as executor:
            futures = {executor.submit(process_request, i): i for i in range(1, args.count + 1)}
            for future in tqdm(concurrent.futures.as_completed(futures), total=args.count, desc="Requests", unit="req"):
                _, score = future.result()
                total_score += score

    # summary
    summary = f"{total_score}/{args.count}"
    print(f"Score summary: {summary}")
    try:
        with open(os.path.join(args.outdir, "summary.txt"), "w", encoding="utf-8") as sf:
            sf.write(summary + "\n")
    except Exception as e:
        print("Failed to write summary:", e, file=sys.stderr)

if __name__ == "__main__":
    main()
