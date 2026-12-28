## 本次变更

- 关联二期需求 / 任务：
- 变更范围（数值内核 / 资料 / 契约 / 文档 / 工程）：

## 不能破坏的边界

- [ ] 未改写 `data/golden/` 与一期校验场 `event4` 的原始内容；若确为契约升级，已单独评审并更新 manifest/baseline。
- [ ] 未将一期参数整定为“二期已重新率定”；未新增实测资料或伪造指标。
- [ ] 模型输入只有版本引用与雨量/蒸发/初始状态，没有参数真值、用户身份或数据库直连。
- [ ] 已实现能力、仅有自动化证据的部分与未验收边界在 README/报告中明确区分，没有把目标写成上线事实。

## 验证证据

- [ ] `python -X utf8 tests/regression.py`（粘贴四场 DC、门禁结果）
- [ ] `python -X utf8 -m pytest tests -q -p no:cacheprovider`（粘贴用例数、skip 原因）
- [ ] `python -X utf8 tools/validate_contract.py`（若契约发生变更）
- [ ] `npx --yes @redocly/cli@2.99.0 lint openapi.yaml --extends=minimal`（若契约发生变更）
- 证据位置（如 `_evidence/<验证主题>/`）：

## 评审

- [ ] 至少一名非作者的评审者已检查差异、证据与剩余风险
- 评审人 / 日期：
- 未关闭风险或后续任务：
