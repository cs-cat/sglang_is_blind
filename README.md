# sglang_is_blind

## 中文

复现SGLang Qwen3.5精度回归问题：验证由提交 `5bdc07d974f6cf236fa765a685453ea5e587a838`（PR #21019）引入的输出质量回归，并测试后续 PR（例如 https://github.com/sgl-project/sglang/pull/22312）是否能修复该问题。

文件
- `post_body.bin` — 提取的 POST body（OpenAI-compatible）
- `replay.py` — 重放脚本（强制 `stream=false`、按请求设置 `seed`、`max_tokens=8192`；将响应写入 `output/` 并生成 `output/summary.txt`）
- `output/` — 当前分支的重放结果（按请求生成 `1.txt`、`2.txt`…）
- `output_fixed/` — 回滚分支的重放结果目录（按请求生成 `1.txt`、`2.txt`…）
- `revert_21019.patch` — 用于回滚可疑 PR 的补丁
- `requirements.txt` — Python 依赖（如需）

快速复现
1. 启动 sglang 服务，端口默认 `30000`。
2. 在仓库根目录执行：
```bash
python replay.py --body post_body.bin --count 30 --url http://<HOST>:30000/v1/chat/completions
```
3. 每次响应写入 `output/`，汇总分数写入 `output/summary.txt`。

测试结果
 - 含提交 `5bdc07d974f6cf236fa765a685453ea5e587a838`（PR #21019）的分支：3/50
 - 回滚分支（应用 `revert_21019.patch`）：49/50
 - 应用 PR https://github.com/sgl-project/sglang/pull/22312 后：输出写入 `output_after_gdn_fix/`，得分 49/50

## English

Minimal reproducible test of SGLang Qwen3.5 output quality regression: verify the output-quality regression introduced by commit `5bdc07d974f6cf236fa765a685453ea5e587a838` (PR #21019) for Qwen3.5, and test whether fix PRs (e.g. https://github.com/sgl-project/sglang/pull/22312) restore correct behavior.

Files
- `post_body.bin` — extracted POST body (OpenAI-compatible)
- `replay.py` — replay script (forces `stream=false`, sets per-request `seed`, sets `max_tokens=8192`; writes responses to `output/` and produces `output/summary.txt`)
- `output/` — replay outputs for the current branch (per-request files: `1.txt`, `2.txt`, ...)
- `output_fixed/` — replay outputs for the reverted/fixed branch (per-request files)
- `revert_21019.patch` — patch to revert the suspect PR
- `requirements.txt` — Python dependencies (if needed)

Quick reproduction
1. Start the sglang server (default port `30000`).
2. From the repository root run:
```bash
python replay.py --body post_body.bin --count 30 --url http://<HOST>:30000/v1/chat/completions
```
3. Per-request outputs are written to `output/`; the aggregated score is written to `output/summary.txt`.

Test results
 - Branch containing commit `5bdc07d974f6cf236fa765a685453ea5e587a838` (PR #21019): 3/50
 - Reverted branch (apply `revert_21019.patch`): 49/50
 - After applying PR https://github.com/sgl-project/sglang/pull/22312: outputs written to `output_after_gdn_fix/`, score 49/50

