| Fault | Injection | Target alive | Client outcome | Verification |
|---|---|---|---|---|
| kill | pumba kill --signal SIGKILL | no | error rate | container stopped, then restored |
| pause | pumba pause --duration hold | no | error rate | container paused, then resumed |
| delay | pumba netem --duration hold delay --time 500 --jitter 100 | yes | p95 latency | tc qdisc read in the target's namespace before, during and after |
| loss | pumba netem --duration hold loss --percent 20 | yes | p95 latency | tc qdisc read in the target's namespace before, during and after |
| bandwidth | pumba netem --duration hold rate --rate 256kbit | yes | p95 latency | tc qdisc read in the target's namespace before, during and after |
| cpu | pumba stress --duration hold --stressors '--cpu 2 --cpu-load 100' | yes | p95 latency | stress process present in the target container |
| memory | pumba stress --duration hold --stressors '--vm 1 --vm-bytes 80%' | yes | p95 latency | stress process present in the target container |
| partial | kubectl delete one of two replicas | yes | error rate | replica count before and after |
