# VERA extraction benchmark results

Cases: 320 · scored 2026-12-08T14:44:27+00:00

| Model | Answers | Valid | Field accuracy | Exact match | Median | p95 | Consistent | Pass |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Gemma-4-E2B-IT | 960 | 96.9% | 92.5% | 58.1% | 2.5 s | 3.0 s | 100.0% | no |
| Gemma-4-E4B-IT | 960 | 100.0% | 98.2% | 81.2% | 2.5 s | 3.1 s | 100.0% | yes |
| Mistral-Small-3.2-24B-Instruct-2506 | 960 | 100.0% | 98.9% | 87.6% | 2.1 s | 3.1 s | 98.8% | yes |
| Qwen3.8-27B | 960 | 100.0% | 99.9% | 99.3% | 8.0 s | 14.1 s | 99.7% | yes |

Pass marks: valid output at least 98%, median at most 10 s, p95 at most 20 s, field accuracy within 2 points of Qwen3.8-27B.

## Accuracy per field

| Field | Gemma-4-E2B-IT | Gemma-4-E4B-IT | Mistral-Small-3.2-24B-Instruct-2506 | Qwen3.8-27B |
| --- | ---: | ---: | ---: | ---: |
| intent | 86.6% | 98.8% | 100.0% | 100.0% |
| booking_ref | 96.9% | 100.0% | 100.0% | 100.0% |
| customer_name | 92.8% | 96.9% | 94.0% | 100.0% |
| service_date | 76.6% | 95.9% | 94.3% | 99.9% |
| time_window | 96.9% | 100.0% | 100.0% | 100.0% |
| from_address | 96.9% | 99.7% | 100.0% | 99.7% |
| to_address | 96.9% | 99.4% | 100.0% | 99.7% |
| volume_m3 | 96.9% | 100.0% | 100.0% | 100.0% |
| delay_minutes | 95.0% | 100.0% | 100.0% | 100.0% |
| phone | 94.1% | 96.2% | 100.0% | 100.0% |
| needs_human | 87.8% | 92.8% | 99.4% | 100.0% |

## Field accuracy per language

| Language | Gemma-4-E2B-IT | Gemma-4-E4B-IT | Mistral-Small-3.2-24B-Instruct-2506 | Qwen3.8-27B |
| --- | ---: | ---: | ---: | ---: |
| en | 98.5% | 99.5% | 98.5% | 100.0% |
| fi | 90.5% | 98.2% | 99.1% | 100.0% |
| sv | 89.2% | 96.1% | 98.8% | 99.7% |
