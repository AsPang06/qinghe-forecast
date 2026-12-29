"""参数集的只读加载与校验。

参数集以 Git 中的 YAML 为唯一来源；数据库只保存其名称、版本与校验和。
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

from xaj import PARAM_NAMES, Params

ROOT = Path(__file__).resolve().parents[2]
PARAM_SETS_DIR = ROOT / "configs" / "params" / "qinghe"


class ConfigError(ValueError):
    """参数集格式或取值不合法。"""


@dataclass(frozen=True)
class ParamSet:
    """一个不可变的命名参数集版本。"""

    name: str
    version: str
    path: Path
    sha256: str
    parameters: Mapping[str, float]
    provenance: Mapping[str, Any]

    def to_engine(self) -> Params:
        """转换为引擎使用的 16 参数对象。"""

        return Params.from_mapping(dict(self.parameters))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_param_document(doc: object, source: str = "<memory>", sha256: str = "") -> ParamSet:
    """校验已解析的 YAML 文档；纯函数，便于质量门禁与单元测试。"""

    label = source
    if not isinstance(doc, dict) or doc.get("schema_version") != 1:
        raise ConfigError(f"{label}: schema_version 必须为 1")
    name, version = doc.get("name"), doc.get("version")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"{label}: name 必须为非空字符串")
    if not isinstance(version, str) or not version.strip():
        raise ConfigError(f"{label}: version 必须为非空字符串")
    params = doc.get("parameters")
    if not isinstance(params, dict):
        raise ConfigError(f"{label}: parameters 必须为映射")
    missing = [key for key in PARAM_NAMES if key not in params]
    extra = sorted(set(params) - set(PARAM_NAMES))
    if missing or extra:
        raise ConfigError(f"{label}: 参数集合不匹配；缺少={missing}，多出={extra}")
    values: dict[str, float] = {}
    for key in PARAM_NAMES:
        value = params[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"{label}: {key} 必须为数值")
        value = float(value)
        if not math.isfinite(value):
            raise ConfigError(f"{label}: {key} 必须为有限数")
        if value < 0 or (key == "K" and value <= 0):
            raise ConfigError(f"{label}: {key} 超出物理下界")
        # 结构约束：不透水比例和消退系数必须位于 [0, 1]；
        # 马斯京根楔蓄权重必须位于 [0, 0.5]。
        if key in {"C", "IM", "CS", "CI", "CG", "X"} and value > 1:
            raise ConfigError(f"{label}: {key} 超出 [0, 1]")
        if key == "X" and value > 0.5:
            raise ConfigError(f"{label}: X 超出 [0, 0.5]")
        values[key] = value
    if values["WUM"] + values["WLM"] + values["WDM"] <= 0:
        raise ConfigError(f"{label}: 张力水容量 WM 必须为正")
    provenance = doc.get("provenance") or {}
    if not isinstance(provenance, dict):
        raise ConfigError(f"{label}: provenance 必须为映射")
    return ParamSet(
        name=name,
        version=version,
        path=Path(source),
        sha256=sha256,
        parameters=values,
        provenance=provenance,
    )


def load_param_set(path: Path | str) -> ParamSet:
    """读取 YAML 并执行显式白名单、有限数和范围校验。"""

    path = Path(path)
    raw = path.read_bytes()
    try:
        doc = yaml.safe_load(raw.decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ConfigError(f"{path}: 无法解析 UTF-8 YAML：{exc}") from exc
    return validate_param_document(doc, source=str(path), sha256=hashlib.sha256(raw).hexdigest())


def load_param_set_text(
    text: str, source: str = "<registered>", expected_sha256: str | None = None
) -> ParamSet:
    """校验登记/传输中的 YAML 文本；摘要按 UTF-8 原始字节计算。

    运行期登记的参数集不依赖共享文件系统：应用把只读副本随内部请求传给
    模型服务，接收方必须同时校验 SHA-256、结构与名称/版本，避免信任调用方
    传入的裸数值参数。
    """

    if not isinstance(text, str) or not text.strip():
        raise ConfigError(f"{source}: YAML 文本不能为空")
    raw = text.encode("utf-8")
    sha256 = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and sha256 != expected_sha256:
        raise ConfigError(f"{source}: YAML 摘要与期望值不一致")
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{source}: 无法解析 UTF-8 YAML：{exc}") from exc
    return validate_param_document(doc, source=source, sha256=sha256)


def load_named_param_set(name: str) -> ParamSet:
    """按名称加载 ``configs/params/qinghe/<name>.yaml``。"""

    if not name or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in name):
        raise ConfigError(f"非法参数集名称：{name!r}")
    return load_param_set(PARAM_SETS_DIR / f"{name}.yaml")
