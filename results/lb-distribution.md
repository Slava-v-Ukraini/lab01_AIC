# k6/lb.js distribution

method | instance | count | share % | lb_requests | http_reqs | http_req_failed | valid | unknown | duplicate_request_id
---|---|---|---|---|---|---|---|---|---
round_robin | app-1 | 200 | 33.33 | 600 | 600 | 0 | 600 | 0 | 0
round_robin | app-2 | 200 | 33.33 | 600 | 600 | 0 | 600 | 0 | 0
round_robin | app-3 | 200 | 33.33 | 600 | 600 | 0 | 600 | 0 | 0
round_robin | TOTAL | 600 | 100 | 600 | 600 | 0 | 600 | 0 | 0
ip_hash | app-1 | 600 | 100.0 | 600 | 600 | 0 | 600 | 0 | 0
ip_hash | TOTAL | 600 | 100 | 600 | 600 | 0 | 600 | 0 | 0
weighted | app-1 | 428 | 71.33 | 600 | 600 | 0 | 600 | 0 | 0
weighted | app-2 | 86 | 14.33 | 600 | 600 | 0 | 600 | 0 | 0
weighted | app-3 | 86 | 14.33 | 600 | 600 | 0 | 600 | 0 | 0
weighted | TOTAL | 600 | 100 | 600 | 600 | 0 | 600 | 0 | 0
smoke_health | app-1 | 8 | 66.67 | 12 | 12 | 0 | 12 | 0 | 0
smoke_health | app-2 | 2 | 16.67 | 12 | 12 | 0 | 12 | 0 | 0
smoke_health | app-3 | 2 | 16.67 | 12 | 12 | 0 | 12 | 0 | 0
smoke_health | TOTAL | 12 | 100 | 12 | 12 | 0 | 12 | 0 | 0
smoke_nonexisting | unknown | 12 | 100.0 | 12 | 12 | 12 | 0 | 12 | 0
smoke_nonexisting | TOTAL | 12 | 100 | 12 | 12 | 12 | 0 | 12 | 0
