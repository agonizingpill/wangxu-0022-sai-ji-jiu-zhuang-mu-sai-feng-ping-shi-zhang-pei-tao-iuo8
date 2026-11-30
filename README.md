# 塞计 · 酒庄木塞封瓶湿胀配套

北岭小酒庄做两种瓶颈规格的小批封装。质控和灌装线 6 人以前把调湿木塞直径与启塞力抄到两台测试仪各自的表格，再凭经验配用。读数误差被归到单侧时，筛查界线会偏移。实测抽检与模型结果也容易串批。备料时来自同一供应商的两个批号外观近似，易误入同一料斗。

这个后台接收调湿试样、瓶颈规格和两套仪表的成对基准，生成单批配套结论、实测抽检依据和封装装斗台账。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18601/health
```

HTTP 网关、直连 API、数据库依次为 18601、19601、18101。接口参数见 `GET /openapi.json`。用 `POST /auth/login` 登录并使用 Bearer token。

| 用户 | 演示密码 | 操作 |
|---|---|---|
| admin | admin-wangxu-demo | 登供应批、玻璃规格与量规对，签适配放行，安排灌装、隔离批次及封线 |
| operator | operator-wangxu-demo | 登调湿规格、量规检样、装盘扫码 |
| viewer | viewer-wangxu-demo | 核对拟合、实际抽检、放行和料斗库存 |

## 中途换瓶口

玻璃瓶不够时，一张灌装单可在中途换一次瓶口，斗里剩下的木塞接着用：

1. 用原调湿塞径与原配对读数（同一材质、同一 5 个百分点湿度档）估计新颈的拔出力；读数不足八对或落在观测跨度外则不换。
2. 新瓶口筛查须在新颈的拉力上下限内，且三只新瓶实拉都合格。任一处不过、或已有不合格实拉留档，就不换。
3. `POST /bottling/{code}/neck-change` 把换口与首盘装盘同时提交：`stopped_filled` 为停机时已实灌的瓶数，`hopper_carry = 已入斗数 - stopped_filled` 转给新段继续用；只有新扫描的盘扣库存，斗余不回补。新段装盘量不得超过尚未入斗的瓶数。
4. 换口后原段不再收盘（`409`），首段瓶数在这个时候就定下来。
5. `POST /bottling/{code}/neck-change` 以 `change_ref` 幂等：同单同内容原样重试返回既有记录，不重复划斗余；内容不同则以 `409` 拒绝。
6. `POST /bottling/{code}/seal` 交 `{"segments": [首段瓶数, 次段瓶数]}`，两段各自按当时的放行单封线，瓶数之和须等于原单。接口查验两段的放行凭证，凭证见 `GET /bottling/{code}/neck-change` 的 `segments[].release_ref`。

## 一次封装班

1. 08:15 确认 `CORK-N11` 有 400 只天然木塞，`NECK-J12` 的实测瓶口为 18.60 mm。
2. 在 57% 相对湿度下试样直径为 24.10 mm。记录 `TRIAL-0815`，由 worker 拟合 5.50 mm 的过盈对应拔出力。
3. worker 归入 55–59% 湿度档，使用 12 对模拟成对试样。预测约 333 N，在 250–395 N 工单范围内，进入抽检。过盈仅为 3.50 mm 的预检将被留置。
4. 08:40 分别实测 `SAMPLE-1`、`SAMPLE-2`、`SAMPLE-3` 的拔出力为 320、334、343 N。另一批测到 411 N，系统保留该次实测并冻结试配。
5. 质控员在 `POST /trials/TRIAL-0815/release` 签发仅适用于此塞批和瓶颈的放行单。
6. 10:00 开 100 瓶灌装任务。扫描本批 60 与 40 只的两盘。即使替批 `CORK-N12` 属于同一材质也禁止混入。
7. 质控盖章，任务恰有 100 只入斗，库存同步减为 300，只读封线记录交下游复核。

## 估计与放行

Deming 回归以调湿塞径减瓶颈孔径作为自变量，拔出力作为因变量。按同材质与每 5 个百分点湿度档筛选校准记录，至少八对。成对记录来自匹配的测试件，按两个参考测量的差值分别估计横轴和纵轴噪声，再取力/过盈方差比。按成对均值及协方差拟合，拒绝跨度外、无可用噪声估计或关系无法判定的数据。返回样本数、斜率、误差比和输入摘要。

同湿度档的三个独立实拉样本均合规才可签适配。负面抽检证据不会被新一轮覆盖。装斗记录按实际扫描盘编号，仅允许同放行批次。每条扣库和登记在同一事务内。被隔离批次不可再投料或封线。

业务文件在 `backend/domain`，数据库定义在 `backend/migrations`。材质枚举位于 `catalog.py`、`010_cork_and_neck.sql` 和 `020_paired_calibration.sql`。试配阶段由 `030_compatibility_trials.sql`、`compatibility_trials.py`、`physical_pulls.py` 和 `compatibility_release.py` 落地。中途换口由 `050_neck_changes.sql`、`neck_changes.py` 与 `hopper_ledger.py` 落地：`run_neck_changes` 记换口与斗余，`bottling_segment_seals` 存两段各自的放行凭证与瓶数，`hopper_loads.segment` 标出盘属于哪一段。角色由 `001_core.sql` 与各路由依赖限制。

Python 3.11/FastAPI、PostgreSQL、Redis、worker 与 Nginx 组成五服务。环境变量模板在 `.env.example`，含口令密钥、端口和 `SEED_DEMO`。本地开发用 `pip install -r backend/requirements.txt`，在 PostgreSQL 与 Redis 可达时设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID`，进入 `backend` 后运行 `uvicorn main:app` 及 `python -m core.queue_worker`。数据和质量阈值用于模拟班次。许可证见 [LICENSE](LICENSE)。
