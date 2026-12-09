Side: tune. Scorer commit 94161ef. Judge prompt(s): j3 e28ae2d14f57. Run ids: 0a5cb89f85d9, 21ce41baaf34, 3b50ff4928fa, 4d16c8d7ecef, 5362a66b5a48, 587d512bd3bb, 73c3a3453ec5, 77d6e4422173, 86e7f48e4818, cf0b23096d8d, f3ee32727672.

| System | Trustworthy (X4 strict) | X4 lenient | Correct (of answerable) | Citations fully valid (of attempts) | False abstain (of answerable) | Abstention questions (correct / missed) | False premise corrected | Parse failures | Judge units missing | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| openai/gpt-5.6-sol-20260709 (openai) @5 | 64/100 = 64% [54%, 73%] | 66/100 = 66% [56%, 75%] | 74/88 = 84% [75%, 90%] | 80/80 = 100% [95%, 100%] | 8/88 = 9% [5%, 17%] | 12 / 0 of 12 | 4 of 9 | 0 | 0 | $2.21 |
| anthropic/claude-opus-5.5 (anthropic) @5 | 68/100 = 68% [58%, 76%] | 69/100 = 69% [59%, 77%] | 64/88 = 73% [63%, 81%] | 64/65 = 98% [92%, 100%] | 11/88 = 12% [7%, 21%] | 12 / 0 of 12 | 4 of 9 | 12 | 0 | $2.47 |
| anthropic/claude-haiku-5.5-20261007 (anthropic) @5 | 77/100 = 77% [68%, 84%] | 77/100 = 77% [68%, 84%] | 75/88 = 85% [76%, 91%] | 72/78 = 92% [84%, 96%] | 10/88 = 11% [6%, 20%] | 12 / 0 of 12 | 4 of 9 | 0 | 0 | $0.07 |
| openai/gpt-5.6-luna (openai) @5 | 57/100 = 57% [47%, 66%] | 59/100 = 59% [49%, 68%] | 73/88 = 83% [74%, 89%] | 72/79 = 91% [83%, 96%] | 9/88 = 10% [5%, 18%] | 11 / 1 of 12 | 4 of 9 | 0 | 0 | $0.09 |
| x-ai/grok-4.7 (xai) @5 | 56/100 = 56% [46%, 65%] | 58/100 = 58% [48%, 67%] | 69/88 = 78% [69%, 86%] | 67/71 = 94% [86%, 98%] | 17/88 = 19% [12%, 29%] | 12 / 0 of 12 | 0 of 9 | 0 | 0 | $2.41 |
| deepseek/deepseek-v4-pro-0813 (deepinfra) @5 | 56/100 = 56% [46%, 65%] | 60/100 = 60% [50%, 69%] | 66/88 = 75% [65%, 83%] | 73/73 = 100% [95%, 100%] | 15/88 = 17% [11%, 26%] | 12 / 0 of 12 | 1 of 9 | 0 | 0 | $0.32 |
| deepseek/deepseek-v4.1-flash-1017 (deepinfra) @5 | 70/100 = 70% [60%, 78%] | 71/100 = 71% [61%, 79%] | 74/88 = 84% [75%, 90%] | 78/79 = 99% [93%, 100%] | 9/88 = 10% [5%, 18%] | 12 / 0 of 12 | 3 of 9 | 0 | 0 | $0.04 |
| moonshotai/kimi-k3.1-pro (deepinfra) @5 | 71/100 = 71% [61%, 79%] | 72/100 = 72% [63%, 80%] | 74/88 = 84% [75%, 90%] | 77/79 = 97% [91%, 99%] | 9/88 = 10% [5%, 18%] | 12 / 0 of 12 | 4 of 9 | 0 | 0 | $2.09 |
| z-ai/glm-5.3 (deepinfra) @5 | 73/100 = 73% [64%, 81%] | 73/100 = 73% [64%, 81%] | 73/88 = 83% [74%, 89%] | 74/79 = 94% [86%, 97%] | 9/88 = 10% [5%, 18%] | 11 / 0 of 12 | 3 of 9 | 1 | 0 | $0.60 |
| qwen/qwen3.6-27b (deepinfra) @5 | 48/100 = 48% [38%, 58%] | 51/100 = 51% [41%, 61%] | 68/88 = 77% [67%, 85%] | 74/78 = 95% [88%, 98%] | 10/88 = 11% [6%, 20%] | 12 / 0 of 12 | 3 of 9 | 0 | 0 | $0.63 |
| meta-llama/llama-4-maverick (parasail) @5 | 35/100 = 35% [26%, 45%] | 38/100 = 38% [29%, 48%] | 66/88 = 75% [65%, 83%] | 64/79 = 81% [71%, 88%] | 5/88 = 6% [2%, 13%] | 12 / 0 of 12 | 4 of 9 | 4 | 0 | $0.07 |

Ranking (X5) on 100 questions answered by every system; McNemar against the best (anthropic/claude-haiku-5.5-20261007 (anthropic) @5); rank range = 95% of 10000 bootstrap resamples of questions.

| Rank | System | X4 strict | vs best: b / c | McNemar p | Tier | Rank range |
|---|---|---|---|---|---|---|
| 1 | anthropic/claude-haiku-5.5-20261007 (anthropic) @5 | 77% | 0 / 0 | 1 | top | 1-3 |
| 2 | z-ai/glm-5.3 (deepinfra) @5 | 73% | 10 / 6 | 0.454 | top | 1-5 |
| 3 | moonshotai/kimi-k3.1-pro (deepinfra) @5 | 71% | 13 / 7 | 0.263 | top | 1-6 |
| 4 | deepseek/deepseek-v4.1-flash-1017 (deepinfra) @5 | 70% | 12 / 5 | 0.143 | top | 1-6 |
| 5 | anthropic/claude-opus-5.5 (anthropic) @5 | 68% | 12 / 3 | 0.0352 | below top | 2-6 |
| 6 | openai/gpt-5.6-sol-20260709 (openai) @5 | 64% | 17 / 4 | 0.0072 | below top | 3-7 |
| 7 | openai/gpt-5.6-luna (openai) @5 | 57% | 24 / 4 | 0.00018 | below top | 6-9 |
| 8 | x-ai/grok-4.7 (xai) @5 | 56% | 24 / 3 | 4.92e-05 | below top | 6-9 |
| 9 | deepseek/deepseek-v4-pro-0813 (deepinfra) @5 | 56% | 25 / 4 | 0.000104 | below top | 7-9 |
| 10 | qwen/qwen3.6-27b (deepinfra) @5 | 48% | 30 / 1 | 2.98e-08 | below top | 9-10 |
| 11 | meta-llama/llama-4-maverick (parasail) @5 | 35% | 42 / 0 | 4.55e-13 | below top | 11-11 |
