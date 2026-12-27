"""F1 交付物的静态契约；不把静态检查冒充实跑 Docker 构建。"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]


class DeploymentAssetTests(unittest.TestCase):
    def test_runtime_pins_are_exact_and_include_http_client(self) -> None:
        def pins(path: Path) -> dict[str, str]:
            result: dict[str, str] = {}
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line or line.startswith("#"):
                    continue
                name, version = line.split("==")
                result[name.lower()] = version
                self.assertRegex(version, r"^[0-9]+(?:\.[0-9]+)*$")
            return result

        direct = pins(ROOT / "requirements.txt")
        locked = pins(ROOT / "requirements.lock")
        self.assertEqual(
            set(direct), {"numpy", "pyyaml", "fastapi", "uvicorn", "httpx"}
        )
        for package, version in direct.items():
            self.assertEqual(locked[package], version)
            self.assertRegex(
                version, r"^\d+\.\d+\.\d+$"
            )
        # 运行期必须有 HTTP 客户端、ASGI 栈与数值内核的传递依赖锁定。
        # FastAPI 0.162 的 telemetry._api 在导入时直接依赖 opentelemetry-api；它是运行期硬依赖，
        # 漏锁会在精简镜像里导致模型服务启动即 ModuleNotFoundError（宿主恰好预装会掩盖它）。
        self.assertTrue(
            {
                "starlette",
                "pydantic",
                "pydantic_core",
                "httpcore",
                "anyio",
                "h11",
                "opentelemetry-api",
            }.issubset(locked)
        )

    def test_dockerfile_is_reproducible_slim_and_non_root(self) -> None:
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertRegex(
            text,
            r"(?m)^FROM python:3\.14\.8-slim-bookworm@sha256:[0-9a-f]{64}$",
        )
        self.assertIn("COPY requirements.lock ./", text)
        self.assertIn("RUN pip install --no-deps -r requirements.lock", text)
        for asset in (
            "src",
            "configs",
            "data/golden",
            "tests/data/qc",
            "web",
        ):
            self.assertRegex(text, rf"(?m)^COPY --chown=10001:10001 {re.escape(asset)} ")
        self.assertIn("USER 10001:10001", text)
        self.assertIn('CMD ["python", "-m", "qinghe.api"]', text)
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", text)
        self.assertIn("PYTHONPATH=/app/src", text)
        # 不将整个带报告、探针库和证据的构建上下文塞进镜像。
        self.assertNotRegex(text, r"(?m)^COPY \. ")

    def test_compose_has_two_services_health_order_and_isolated_volumes(self) -> None:
        compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
        self.assertEqual(set(compose["services"]), {"backend", "model-service"})
        self.assertEqual(set(compose["volumes"]), {"app-data", "model-data"})
        backend = compose["services"]["backend"]
        model = compose["services"]["model-service"]
        self.assertEqual(model["command"], ["python", "-m", "qinghe.model_service"])
        self.assertEqual(backend["command"], ["python", "-m", "qinghe.api"])
        self.assertEqual(
            backend["depends_on"]["model-service"]["condition"], "service_healthy"
        )
        self.assertEqual(model["volumes"], ["model-data:/data"])
        self.assertEqual(backend["volumes"], ["app-data:/data"])
        self.assertNotIn("ports", model)
        self.assertEqual(model["expose"], ["8001"])
        self.assertTrue(backend["ports"][0].startswith("127.0.0.1:"))
        for service in (backend, model):
            self.assertTrue(service["read_only"])
            self.assertEqual(service["cap_drop"], ["ALL"])
            self.assertIn("no-new-privileges:true", service["security_opt"])
            self.assertIn("healthcheck", service)
            self.assertIn("urllib.request", " ".join(service["healthcheck"]["test"]))
        self.assertEqual(
            model["environment"]["QINGHE_INTERNAL_TOKEN"],
            backend["environment"]["QINGHE_INTERNAL_TOKEN"],
        )
        self.assertEqual(
            model["environment"]["QINGHE_MODEL_DB_PATH"],
            backend["environment"]["QINGHE_MODEL_DB_PATH"],
        )
        self.assertEqual(
            backend["environment"]["QINGHE_MODEL_URL"], "http://model-service:8001"
        )
        self.assertGreaterEqual(
            len(backend["environment"]["QINGHE_BOOTSTRAP_PASSWORD"]), 8
        )
        self.assertEqual(backend["environment"]["QINGHE_APP_DB_PATH"], "/data/qinghe-app.sqlite3")
        self.assertEqual(backend["environment"]["QINGHE_QC_INBOX_DIR"], "/data/inbox")
        self.assertEqual(
            backend["environment"]["QINGHE_NOTIFICATION_LOG_PATH"],
            "/data/notifications.jsonl",
        )

    def test_dockerignore_excludes_runtime_secrets_and_keeps_qc_fixtures(self) -> None:
        lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        ignored = [line for line in lines if line and not line.startswith("#")]
        for required in (".git", ".tools", "var", "_probe", "_evidence", "report", ".env"):
            self.assertIn(required, ignored)
        self.assertIn("tests/*.py", ignored)
        self.assertIn("tests/data/*", ignored)
        self.assertIn("!tests/data/qc", ignored)
        self.assertNotIn("tests", ignored)
        qc_dir = ROOT / "tests" / "data" / "qc"
        self.assertEqual(len(list(qc_dir.glob("event1_*.csv"))), 4)


if __name__ == "__main__":
    unittest.main()
