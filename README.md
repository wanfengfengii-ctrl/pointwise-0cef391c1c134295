# 河畔朗读会提示服务

主持人从纸面校样发布词表，按当天议程开场。参与者按具名卡提请或撤回，带读员预览合卡并发卡。主持人根据实际亮屏及逐笔结论归档。服务使用 Python 3.11 标准库和两份独立的 SQLite 库。

## 启动和核对

```text
python3 -B check_project.py
python3 -B demo.py
python3 -B incident.py
```

`check_project.py` 运行 `tests` 包的完整回归。`demo.py` 根据 `samples/saturday.json` 启动两个环回 HTTP 服务，以新库输出场次、预览、实显、逐笔记录和闭场结果。可用 `--sample` 指定另一个项目内样例。`incident.py` 用原回归使用的停点和重开夹具核对事故。实显内容、覆盖、续办或查单不符时，该入口以失败退出。

`.pointwise-runtime.json` 是版本 1 的 API 运行清单。`setup` 列准备命令，`start`、`verify`、`demo` 各保存一条 argv；启动用 `POINTWISE_HOST` 和 `POINTWISE_PORT`，`readiness_path` 指向 `/ready`。配对入口也可手动运行。

```text
python3 -B serve_pair.py --host 127.0.0.1 --port 8090 --data-dir reading-data
```

分别启动时，先启动屏端再启动控台，业务请求发往控台端口。

```text
python3 -B -m display.http_screen --db screen.sqlite3 --port 8091
python3 -B -m sessions.http_api --db console.sqlite3 --port 8090 --screen-port 8091
```

服务只监听环回地址。一套控台使用一套配对的屏端，两端各自提交。以原数据库路径重开，已经保存的事实与报告按原号可查。屏端记录即本地应用的实显事实。

## 控台 JSON HTTP

标识由字母、数字及 `._:-` 组成，以字母或数字开头。POST 传 JSON 对象，GET 查询值按通常的 URL 编码传入。

| 方法与路径 | 输入 | 业务返回 |
| --- | --- | --- |
| `POST /publish` | `proof`、`words`，每项含 `word`、`text`、`position` | `published` 和封存 `version`。同校样同参复领，异参冲突 |
| `GET /wordbook?version=V-saturday` | `version` | 封存版的校样号、词文和顺位 |
| `POST /open` | `session`、`version`、`segments`，每段含 `segment`、`cards` | `open`、场次、绑定版及从 1 开始的段序 |
| `POST /request` | `number`、`card`、`word` | 提请编辑记录，首次正式受理为 `accepted` |
| `POST /withdraw` | `number`、`request` | 成功为 `withdrawn`，`request` 指原提请号 |
| `POST /preview` | `card` | `preview`、绑定版、当前 `gate`、暂定词列和逐笔来源 |
| `POST /emit` | `number`、`card` | `lit` 和 `emission`，或 `empty`、`pending`、`retryable` |
| `GET /lookup?number=P-B` | 提请、撤回或发卡 `number` | 对应业务记录。逐笔履约返回 `fulfilled` 和实显号 |
| `POST /close` | `session`、闭场 `number` | `closed` 和 `report` 领取号 |
| `GET /report?report=R-close-saturday` | `report` | 冻结的场次、词版、实显、逐笔提请及撤回记录 |

例如 `POST /request` 的请求体可以是 `{"number":"P-A","card":"K1","word":"slow"}`。词列按正整数 `position` 严格升序录入，允许顺位留空档，词身份及位置在同一版内唯一，文字须含可见内容。场次固定绑定已封存版。每段至少一张卡，卡号在这套控台内唯一。开场校验失败回滚整次开场。

提请、撤回、发卡共用一个号码域。校样号与闭场号各有自己的号码域。已登记的同号异参返回 `409 number_conflict`，同参返回对应动作的当前结局。提请履约以 `/lookup` 为准，重复 `/request` 领取编辑记录。待查返回 HTTP 202，暂未正式生效。待查编辑重新核验后如被拒绝，按原号返回 `rejected` 和 `reason`。即时输入错误返回 400，未找到返回 404，业务冲突返回 409，错误体含 `error` 和 `detail`。

## 合卡、查结和闭场

预览只反映当次读取。预览之后、发卡之前的新增和撤回仍可正式受理。首次实显使用当时本卡正式受理且仍有效的提请。词面按封存版顺位升序、同词只显示一次，覆盖保留每笔原提请号和该笔词身份。屏端实显顺位按实际亮屏排序，发起和查结次序可以不同。

同卡编辑与在途发卡的先后未明时，编辑可随原号待查，仍未得知屏端结局时不报正式受理或履约。其他卡照常办理。另一发卡号竞争同一张在途卡时返回 `409 card_busy`。对待查发卡号执行 `/lookup` 会查结尝试。查到已亮时返回原实显。查实未亮时，旧尝试此后不得亮屏，结清编辑后返回 `retryable`。同号同参可按续办时的有效提请重新发卡。传输仍失答时保留待查。重投原号 `/emit` 也可查结和续办。已亮卡只复领原实显。空卡无实显号，以后有有效请求时可用新发卡号办理。

待查编辑在卡已亮而未受理时，提请按原号查到 `rejected` 和 `card_already_lit`，针对已履约请求的待查撤回查到 `rejected` 和 `already_displayed`。闭场前须结清本场待查和待办业务，包含可续办的发卡单及正式受理但尚未处理的提请。闭场失败保留开场状态且无报告或领取号。闭场后可凭原号领取固定结果，报告与屏端实际实显及逐笔查单一致。

屏端 `GET /history?session=riverbank` 返回实际实显顺位，`GET /emission?emission=E-1` 返回指定实显。配对控台通过 `POST /deliver` 和 `POST /settle` 交接发卡尝试，测试夹具可以把同一次交付原样重投。已查实未亮的尝试原样重投仍返回 `not_lit`，已亮尝试原样重投仍返回同一 `lit` 结果，已结尝试的异参投递返回 `409 attempt_conflict`。

工作日样例中，K1 有两笔「重读」和甲的「放慢」。预览后甲撤回，丁另提「重读」。实际 K1 应只亮一次「重读」，覆盖乙、丙、丁，K2 正常亮「放慢」。按原号查单及闭场可核对两张卡的实显顺位和各笔结论。
