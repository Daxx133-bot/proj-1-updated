| Block | Purpose | Runs | Hours |
|---|---|---|---|
| A core | every service x every fault available in the environment, medium load, default mix | 420 | 37 |
| A core k8s | Online Boutique has no Compose deployment, so its core block runs on Kubernetes | 144 | 13 |
| B resilience | resilience mechanisms, five stratified services per gRPC application | 360 | 32 |
| C environment | the same services under Compose and Kubernetes, for the environment contrast | 60 | 5 |
| D workload | traffic intensity and request mix | 144 | 13 |
| null | no fault (A/A), for threshold calibration and false-positive rates | 118 | 10 |
| total |  | 1246 | 111 |
