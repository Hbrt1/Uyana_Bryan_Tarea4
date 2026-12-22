import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from scripts.evaluar_aplicacion import assess_metrics
from scripts.evaluar_aplicacion import percentile_90
from scripts.evaluar_aplicacion import run_scenario
from scripts.evaluar_aplicacion import validate_response


class PruebasEvaluacionAplicacion(unittest.TestCase):
    def test_salud_acepta_http_200(self):
        self.assertIsNone(validate_response("/salud", 200, b"", 5))

    def test_salud_rechaza_estado_http_incorrecto(self):
        self.assertIn(
            "recibido 503",
            validate_response("/salud", 503, b"", 5),
        )

    def test_limite_acepta_el_valor_esperado(self):
        body = json.dumps({"limite_pedidos": 5}).encode("utf-8")
        self.assertIsNone(validate_response("/pedidos/limite", 200, body, 5))

    def test_limite_rechaza_un_valor_diferente(self):
        body = json.dumps({"limite_pedidos": 10}).encode("utf-8")
        self.assertIn(
            "límite esperado 5",
            validate_response("/pedidos/limite", 200, body, 5),
        )

    def test_p90_usa_rango_mas_cercano(self):
        self.assertEqual(percentile_90(list(range(1, 21))), 18)

    @patch("scripts.evaluar_aplicacion.request_route")
    def test_escenario_realiza_20_solicitudes_por_ruta(self, request_route):
        def successful_request(_base_url, route):
            if route == "/salud":
                return 200, b"", None
            return 200, b'{"limite_pedidos": 5}', None

        request_route.side_effect = successful_request

        with contextlib.redirect_stdout(io.StringIO()):
            result = run_scenario("http://localhost", 5, "dev")

        self.assertEqual(result, 0)
        self.assertEqual(request_route.call_count, 40)
        routes = [call.args[1] for call in request_route.call_args_list]
        self.assertEqual(routes.count("/salud"), 20)
        self.assertEqual(routes.count("/pedidos/limite"), 20)

    @patch("scripts.evaluar_aplicacion.request_route")
    def test_escenario_problematico_registra_metricas_antes_de_fallar(
        self,
        request_route,
    ):
        def misconfigured_request(_base_url, route):
            if route == "/salud":
                return 200, b"", None
            return 200, b'{"limite_pedidos": 20}', None

        request_route.side_effect = misconfigured_request

        with tempfile.TemporaryDirectory() as directory:
            summary_path = os.path.join(directory, "summary.md")
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": summary_path}):
                with contextlib.redirect_stdout(io.StringIO()):
                    with contextlib.redirect_stderr(io.StringIO()):
                        result = run_scenario(
                            "http://localhost",
                            5,
                            "problematico",
                        )

            with open(summary_path, encoding="utf-8") as summary:
                report = summary.read()

        self.assertEqual(result, 1)
        self.assertIn("20/40 (50.00%;", report)
        self.assertIn("p90 `/salud`", report)
        self.assertIn("p90 `/pedidos/limite`", report)

    def test_metricas_aceptan_limites_inclusivos(self):
        latencies = {
            "/salud": [500.0] * 20,
            "/pedidos/limite": [500.0] * 20,
        }
        metrics = assess_metrics(latencies, 0)
        self.assertEqual(metrics["failures"], [])

    def test_metricas_rechazan_tasa_de_errores_superior_a_uno_por_ciento(self):
        latencies = {
            "/salud": [10.0] * 20,
            "/pedidos/limite": [10.0] * 20,
        }
        metrics = assess_metrics(latencies, 1)
        self.assertGreater(metrics["error_rate"], 1.0)
        self.assertTrue(
            any("tasa de errores" in item for item in metrics["failures"])
        )

    def test_metricas_rechazan_p90_superior_a_500_ms(self):
        latencies = {
            "/salud": [100.0] * 17 + [501.0] * 3,
            "/pedidos/limite": [100.0] * 20,
        }
        metrics = assess_metrics(latencies, 0)
        self.assertGreater(metrics["p90_by_route"]["/salud"], 500.0)
        self.assertTrue(
            any("p90 de /salud" in item for item in metrics["failures"])
        )


if __name__ == "__main__":
    unittest.main()
