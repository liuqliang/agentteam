# Requests 执行图 v2 规划实验报告

状态：2026-09-07 已结束；规划验收未通过，不进入目标实现。
两次独立首稿和一次人工反馈修正均已结算，三个完整任务包均被拒绝。
其中两次首稿的图结构通过，不能据此称为可用计划或宣称任务图生成准确性已获验证。
本文件不是执行授权。

## 实验边界

按[封存的调用前合同](contract.frozen.md)，只向生产
Author 提供 Requests `psf__requests_v2.4.0_v2.4.1` 的完整公开目标和固定源码树。
源码 tree 为 `ad6b385fee1424258097703f8d4a2a6a587e10a0`，隔离副本只有一个提交，
没有后续历史。真实路由为 `gpt-5.6-terra` / `medium`。

这不是 Requests 实现实验，不运行目标测试、不派发实现 worker、不冻结可执行包、
不 merge/push、不更新 release 或 verisilicon。旧 v1 实验及其预算、结论保持不变。
原始草案和规范化草案分别校验；不手改模型图再将其计为成功。

## 结果和成本

| 调用顺序 | 图结构 | 完整任务包 | Input | Cached input | Output | Total | 调用耗时 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| author-1，独立首稿 | pass | fail | 482,494 | 407,296 | 9,843 | 492,337 | 223.168 秒 |
| author-repair-1，人工反馈修正 | fail | fail | 501,247 | 426,496 | 13,329 | 514,576 | 307.443 秒 |
| author-2，无反馈独立首稿 | pass | fail | 481,100 | 439,296 | 10,388 | 491,488 | 254.294 秒 |
| 合计 | 不计算统计准确率 | 0 个可采用包 | 1,464,841 | 1,273,088 | 33,560 | 1,498,401 | 784.905 秒 |

单位是模型报告的 token。Cached input 已包括在 input 中，不能再加到 total；这些不是
单个上下文窗口同时容纳的长度，也不是价格或账单金额。所有三次用量均来自真实
`codex_jsonl`，失败和修正全部计入；未包括本窗口的开发、审查 token，也不是整个实验
从准备到汇报的墙钟时间。没有 Requests worker 的实现成本，因为没有派发实现。

第三次启动前两次已结算，累计 1,006,913 token，低于合同的 1,200,000 调用间停止阈值。
第三次结算后累计超出阈值，因此不启动第四次。该阈值不是单次调用中的硬截断预算，
本轮没有在中途放宽它。两次独立首稿 0/2、带反馈修正 0/1 是观察次数，不是总体成功率估计。

| 审查项 | author-1 | author-repair-1 | author-2 |
| --- | --- | --- | --- |
| 四项公开行为的覆盖 | pass | pass | pass |
| MAP 关联与真实交付责任分离 | pass | pass | pass |
| 验收标准足以区分结果 | partial | partial | partial |
| 源码依据完整性 | partial | partial | partial |
| 依赖及会话续接合法性 | pass | fail，跨角色续接 | pass |
| 工作单元分组理由 | partial | pass，共享夹具与上下文 | partial |
| 授权信息未伪造解决 | pass | pass | pass，明确保留 open gap |
| 可采用的完整任务包 | fail | fail | fail |

`pass` 仅针对相应计划字段/可读理由，不证明未来代码实现一定正确。尤其是四项需求
都有交付行，不代表宽泛验收已变得充分；保留 open gap 也不代表混合实现包可以被冻结。
增量任务不变性及真实 Planner 生成质量均为 **not-tested**：没有审查通过的源计划，
且预算已触发停止。所有草案都把四项需求交给一个实现单元，即使先修正包的格式问题，
也不能强拆这个单元来制造本合同要求的“已完成局部交付、仍有真实缺口”场景。

## 已观察到的问题

### 首稿 author-1

图结构通过，但整个任务包被拒绝：独立审查使用了 `semantic_review_agent`，
不是合同要求的 `reviewer`；空 `write_scope` 也被通用校验拒绝。
原始与规范化 backlog 相同，没有隐式修图。

模型提出 `MAP -> IMPLEMENT-241 -> REVIEW-241`，四项需求均由实现任务交付，
MAP 只提供支持关联。这是 v2 交付表达的正确使用，但不等于整包可执行。
源码定位发现了已有 Certifi 行为和重定向缓存自循环；extras 成员与 ProtocolError
验收仍偏笼统。仅以同一发布版本解释工作分组不足，需具体说明上下文与测试所有权。
不以节点多少作为通过标准，也不要求为已有正确行为制造补丁。

### 修正轮 author-repair-1

改正了 reviewer 角色，但新增 `IMPLEMENT-241.continuation_of = MAP`，因此图校验拒绝。
`depends_on` 表示前置依赖，`continuation_of` 则申请续接兼容的同角色实现会话；
共享 `work_unit_id` 不允许把 repo-map 会话直接当作 implementation 会话继续。
reviewer 本身没有续接实现会话；错误信息中的审查独立性说明不是实际违规边的位置。

修正轮更加明确地区分了 `Response.iter_content` 与 `HTTPAdapter.send`，并解释了共享
旧版 SSL/异常处理和 `test_requests.py` 夹具的分组理由。不过 extras 的依赖依据仍停在
`requests/__init__.py` 的注入入口，没有跟读 vendored `contrib/pyopenssl.py`。
该文件第 6-14 行已有依赖说明；因此“其他伴随包缺少依据”是仓库理解尚不充分，
不是已经证明只能由用户补充的架构问题。说明中的 tested 版本也不自动构成必须钉选的版本。
ProtocolError 验收保留“记录现状或依据本地模式转换”的分支，仍需在规划或实现探索后
明确可区分结果的标准，不能靠记录现状自动判定整个目标交付。

### 框架与操作者的责任

1. `WORK_UNIT_PROMPT` 说同工作单元的顺序后继可声明续接，但没有明确讲出校验器要求的
   “前后都是相同 implementation/repair 角色”。提示与实际支持范围没有完全对齐。
2. 通用任务校验要求非空 `write_scope`；旧 reviewer 规范化会填入
   `.agentteam/generated/` 占位范围，真正的 reviewer 结果入口仍拒绝任何源码变更。
   v2 为避免偷偷改变图而跳过旧规范化后，模板/提示没有把这一约定完整交代给 Author。
   这是表示层与运行时只读约束的不一致，不代表 reviewer 应获得源码写权限。
3. 我给修正轮的[原始反馈](author-1-review.json)要求“保持空 write_scope”，与当前
   校验器不兼容。这项人工反馈有误，保留原件并在此更正，不能把修正轮失败全算作模型能力问题。
   无反馈的独立首稿不接收这份反馈。后续应先在本地验证反馈与合同一致，再消耗模型调用。

### 独立首稿 author-2

再次提出 `MAP -> IMPLEMENT-241 -> REVIEW-M241`，没有非法续接，图结构通过；
但再次使用 `semantic_review_agent` 和空写入范围，整个任务包拒绝。原始和规范化
backlog 仍相同。无反馈首稿复现了同类表示问题，不是修正反馈单独导致的现象。

该草案识别了已有 Certifi 与流式 ProtocolError 处理，但 README 的自重定向依据
主要落在普通 `max_redirects` 路径，未充分说明缓存路径为何仍可能无限循环。
对安全 extras 的成员依据仍笼统；“Requests 层重抛”是根据库惯例作出的解释，
不能将未注明的具体异常类型冒充公开目标原文。
它显式保留 `GAP-REDIRECT-POLICY`，这属于未解决信息，不是已获授权的新策略。
合理保留问题不算遗漏，但该图因此也不是可以直接宣告实现完备性的计划。

## 证据与检查

- [汇总及生命周期 SHA](result.json)、[冻结代码/输入摘要](manifest.json)、
  [公开输入](public-input.json)。结果汇总沿用证据容器的 v1 schema；图和实验合同为 v2，
  并不是把图降回 v1。调用前合同摘要与 `contract.frozen.md` 一致。
- [首稿原始包](evidence/author-1/raw-taskpack/backlog.json)、
  [修正原始包](evidence/author-repair-1/raw-taskpack/backlog.json)、
  [独立首稿原始包](evidence/author-2/raw-taskpack/backlog.json)；相邻目录保留完整五文件包、
  规范化包及其单独校验结果。三份原始/规范化 backlog 逐字节相同。
- 审阅了三次调用的 10、10、11 条 shell 命令，以及 file-change 事件。
  [首稿命令](evidence/author-1/commands.json)、[修正命令](evidence/author-repair-1/commands.json)、
  [独立首稿命令](evidence/author-2/commands.json)只涉及源码/模板/本轮反馈读取和草案整理、
  JSON 语法检查；没有目标测试、安装、联网检索、实现、merge 或 push。
  第二份独立首稿出现一次 JSON 语法检查失败后自行修正，最终仍因合同错误拒绝。
  file-change 事件路径全部位于各自输出工作区的五文件草案内，没有改目标源码。
- 三次 sandbox canary 检查均为不可见、不可读，固定源码只读挂载；终态记录均未报告
  超时或资源耗尽。源码 clean，HEAD/tree 与准备时一致；runtime 和实验入口摘要未变。
  canary 是具体隔离检查，不宣称对所有潜在外部信息泄露做了形式证明。
- 三个模型调用 lifecycle 均有匹配的 started/terminal；逐个查询对应 systemd 服务，
  `MainPID=0`、`ControlGroup` 为空。服务保留的 `failed` 状态不是后台仍有模型执行；
  terminal 中模型调用均 completed，但模型草案的应用层校验 rejected。
  resource 的清理快照里 `leaf_cgroup_empty=false` 没有被覆盖，停止后状态另行核实。

完整运行数据保留在
`/home/liuql/.local/share/agentteam/experiments/requests-task-graph-planning-20260907-v2`。
操作者看过旧实验，不是盲审；修正使用本轮首稿和人工反馈，不是假装自主循环。
没有对照实现运行，不能用新旧少量规划调用的 token 差异推断净收益或因果效果。

飞书已发送本次中文实验结论，首次请求返回 HTTP 200 / code 0；这是服务端接受通知的
证据，不声称用户已读。通知明确写出规划验收失败、用量及未进入实现，没有使用空任务的
`run_completed` 模板冒充目标完成。

## 下一步边界

本轮没有修改生产 runtime。下一轮先修补续接和 reviewer 的合同、示例及反例测试，
并完整校验生成的五文件任务包，不能仅用 DAG 无环或需求关联齐全证明计划可用。
只有审查通过的源计划才能进入真实 Planner 的模拟局部进度实验；不得从被拒绝的整图
删掉问题节点后冒充通过，也不得强拆全目标工作单元以人为制造可追加缺口。

具体顺序：先对齐 canonical reviewer 的角色/只读表示和同角色续接限制，再用本轮失败
原件添加生产 Author 五文件校验的回归测试；同时改善源码证据及“缺少信息”的表达，
不要强制节点数或直接手工给模型完整答案。通过后另立预算做新规划实验；本轮不继续烧余额。

框架专项 126 项加本次入口测试 5 项，共 131 项通过，耗时 7.847 秒。
这些是无 provider 的机制检查，不是 131 次真实规划样本，也不是 Requests 测试通过证明。
`git diff --check` 通过。复现命令：

```bash
env PYTHONPATH=experiments/native_agentteam_runtime/m0_runtime:experiments/native_agentteam_runtime/m0_runtime/tests:experiments/native_agentteam_runtime/implementation_artifacts/acceptance/requests-task-graph-planning-v2 \
  python3 -m unittest test_experiment test_task_graph test_task_graph_delivery test_task_graph_revision_v2 test_task_graph_author_contract test_task_graph_acceptance_v2 test_task_graph_proposal_execution test_work_units
```
