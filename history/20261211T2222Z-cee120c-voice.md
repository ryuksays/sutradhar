# Narrator QA, run 1

Score = 3.5*fidelity + 0.25*naturalness + 0.25*pronunciation + 0.15*pacing (max 10). Must pass: fidelity >= 0.85 and no instructions read aloud.

lang | cand | voice | style | pass | score | fid | nat | pron | pace | tts s | issues / error
--- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | ---
en | A | Kore | no | PASS | 9.68 | 1.0 | 9.0 | 10.0 | 9.5 | 6.2 | 
en | B | Kore | yes | FAIL | 0 | - | - | - | - | 8.1 | ClientError: 403 PERMISSION_DENIED. {'error': {'code': 403, 'message': 'Access requires an eligible paid billing account in a supported region, subject to our terms and policies.', 'status': 'PERMISSION_DENIED'}}
en | C | Sulafat | yes | FAIL | 0 | - | - | - | - | 8.0 | ClientError: 403 PERMISSION_DENIED. {'error': {'code': 403, 'message': 'Access requires an eligible paid billing account in a supported region, subject to our terms and policies.', 'status': 'PERMISSION_DENIED'}}
en | D | Charon | yes | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403
hi | A | Kore | no | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403
hi | B | Kore | yes | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403
hi | C | Sulafat | yes | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403
hi | D | Charon | yes | FAIL | 0 | - | - | - | - | 12.4 | ClientError: 403 PERMISSION_DENIED. {'error': {'code': 403, 'message': 'Access requires an eligible paid billing account in a supported region, subject to our terms and policies.', 'status': 'PERMISSION_DENIED'}}
mr | A | Kore | no | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403
mr | B | Kore | yes | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403
mr | C | Sulafat | yes | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403
mr | D | Charon | yes | FAIL | 0 | - | - | - | - | - | GeminiError: api error 403

## Winners
- en: candidate A (Kore, style off) score 9.68
- hi: NO candidate passed
- mr: NO candidate passed
