Side: holdout. Scorer commit 94161ef. Judge prompt(s): j3 e28ae2d14f57. Run ids: 198cdbe69f87, 2c2c300c02c1, 2c311281ca90, 50cf03f5e0aa, 5db08f76eaec, 7086268b8a78, 8bbf9658b66b, 911f6264b0f5, aad2e80669e8, c388b9ba828f, d0e499b2579e.

| System | Trustworthy (X4 strict) | X4 lenient | Correct (of answerable) | Citations fully valid (of attempts) | False abstain (of answerable) | Abstention questions (correct / missed) | False premise corrected | Parse failures | Judge units missing | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| anthropic/claude-haiku-5.5-20261007 (anthropic) @5 | 21/25 = 84% [65%, 94%] | 21/25 = 84% [65%, 94%] | 23/24 = 96% [80%, 99%] | 21/23 = 91% [73%, 98%] | 1/24 = 4% [1%, 20%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.02 |
| anthropic/claude-opus-5.5 (anthropic) @5 | 17/25 = 68% [48%, 83%] | 17/25 = 68% [48%, 83%] | 19/24 = 79% [60%, 91%] | 18/19 = 95% [75%, 99%] | 1/24 = 4% [1%, 20%] | 1 / 0 of 1 | 1 of 1 | 4 | 0 | $0.64 |
| deepseek/deepseek-v4-pro-0813 (deepinfra) @5 | 16/25 = 64% [45%, 80%] | 16/25 = 64% [45%, 80%] | 20/24 = 83% [64%, 93%] | 20/21 = 95% [77%, 99%] | 3/24 = 12% [4%, 31%] | 1 / 0 of 1 | 0 of 1 | 0 | 0 | $0.08 |
| deepseek/deepseek-v4.1-flash-1017 (deepinfra) @5 | 17/25 = 68% [48%, 83%] | 18/25 = 72% [52%, 86%] | 22/24 = 92% [74%, 98%] | 23/23 = 100% [86%, 100%] | 1/24 = 4% [1%, 20%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.01 |
| moonshotai/kimi-k3.1-pro (deepinfra) @5 | 18/25 = 72% [52%, 86%] | 19/25 = 76% [57%, 89%] | 23/24 = 96% [80%, 99%] | 23/24 = 96% [80%, 99%] | 0/24 = 0% [0%, 14%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.55 |
| openai/gpt-5.6-luna (openai) @5 | 16/25 = 64% [45%, 80%] | 17/25 = 68% [48%, 83%] | 22/24 = 92% [74%, 98%] | 23/24 = 96% [80%, 99%] | 0/24 = 0% [0%, 14%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.02 |
| openai/gpt-5.6-sol-20260709 (openai) @5 | 17/25 = 68% [48%, 83%] | 18/25 = 72% [52%, 86%] | 23/24 = 96% [80%, 99%] | 24/24 = 100% [86%, 100%] | 0/24 = 0% [0%, 14%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.56 |
| qwen/qwen3.6-27b (deepinfra) @5 | 12/25 = 48% [30%, 67%] | 13/25 = 52% [33%, 70%] | 22/24 = 92% [74%, 98%] | 22/23 = 96% [79%, 99%] | 1/24 = 4% [1%, 20%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.17 |
| x-ai/grok-4.7 (xai) @5 | 12/25 = 48% [30%, 67%] | 12/25 = 48% [30%, 67%] | 21/24 = 88% [69%, 96%] | 22/22 = 100% [85%, 100%] | 2/24 = 8% [2%, 26%] | 1 / 0 of 1 | 0 of 1 | 0 | 0 | $0.82 |
| z-ai/glm-5.3 (deepinfra) @5 | 22/25 = 88% [70%, 96%] | 22/25 = 88% [70%, 96%] | 24/24 = 100% [86%, 100%] | 23/24 = 96% [80%, 99%] | 0/24 = 0% [0%, 14%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.15 |
| meta-llama/llama-4-maverick (parasail) @5 | 9/25 = 36% [20%, 55%] | 11/25 = 44% [27%, 63%] | 23/24 = 96% [80%, 99%] | 22/24 = 92% [74%, 98%] | 0/24 = 0% [0%, 14%] | 1 / 0 of 1 | 1 of 1 | 0 | 0 | $0.02 |

Ranking (X5) on 25 questions answered by every system; McNemar against the best (z-ai/glm-5.3 (deepinfra) @5); rank range = 95% of 10000 bootstrap resamples of questions.

| Rank | System | X4 strict | vs best: b / c | McNemar p | Tier | Rank range |
|---|---|---|---|---|---|---|
| 1 | z-ai/glm-5.3 (deepinfra) @5 | 88% | 0 / 0 | 1 | top | 1-3 |
| 2 | anthropic/claude-haiku-5.5-20261007 (anthropic) @5 | 84% | 2 / 1 | 1 | top | 1-4 |
| 3 | moonshotai/kimi-k3.1-pro (deepinfra) @5 | 72% | 5 / 1 | 0.219 | top | 2-8 |
| 4 | anthropic/claude-opus-5.5 (anthropic) @5 | 68% | 5 / 0 | 0.0625 | top | 2-9 |
| 5 | deepseek/deepseek-v4.1-flash-1017 (deepinfra) @5 | 68% | 6 / 1 | 0.125 | top | 2-8 |
| 6 | openai/gpt-5.6-sol-20260709 (openai) @5 | 68% | 6 / 1 | 0.125 | top | 2-8 |
| 7 | deepseek/deepseek-v4-pro-0813 (deepinfra) @5 | 64% | 7 / 1 | 0.0703 | top | 3-9 |
| 8 | openai/gpt-5.6-luna (openai) @5 | 64% | 7 / 1 | 0.0703 | top | 2-10 |
| 9 | qwen/qwen3.6-27b (deepinfra) @5 | 48% | 11 / 1 | 0.00635 | below top | 7-10 |
| 10 | x-ai/grok-4.7 (xai) @5 | 48% | 11 / 1 | 0.00635 | below top | 6-11 |
| 11 | meta-llama/llama-4-maverick (parasail) @5 | 36% | 14 / 1 | 0.000977 | below top | 9-11 |
