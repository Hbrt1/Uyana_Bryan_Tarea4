import argparse
import json
import math
import os
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


REQUESTS_PER_ENDPOINT = 20
MAX_ERROR_RATE_PERCENT = 1.0
MAX_P90_MS = 500.0
REQUEST_TIMEOUT_SECONDS = 3
ROUTES = ("/salud", "/pedidos/limite")


class NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


HTTP_OPENER = build_opener(NoRedirectHandler())


def percentile_90(values):
    if not values:
        raise ValueError("Se necesita al menos una medición para calcular p90")
    ordered = sorted(values)
    rank = math.ceil(0.9 * len(ordered))
    return ordered[rank - 1]


def validate_response(route, status, body, expected_limit):
    if status != 200:
        return "HTTP esperado 200, recibido {}".format(status)

    if route == "/pedidos/limite":
        try:
            data = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            return "respuesta JSON inválida: {}".format(error)

        limit = data.get("limite_pedidos") if isinstance(data, dict) else None
        if type(limit) is not int or limit != expected_limit:
            return "límite esperado {}, recibido {!r}".format(
                expected_limit,
                limit,
            )

    return None


def request_route(base_url, route):
    request = Request(
        base_url.rstrip("/") + route,
        headers={"Accept": "application/json"},
    )
    try:
        with HTTP_OPENER.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return response.status, response.read(), None
    except HTTPError as error:
        return error.code, error.read(), None
    except (URLError, TimeoutError, OSError) as error:
        return None, b"", "falló la solicitud: {}".format(error)


def assess_metrics(latencies_by_route, error_count):
    request_count = sum(len(values) for values in latencies_by_route.values())
    if request_count == 0:
        raise ValueError("No se realizaron solicitudes")
    if error_count < 0 or error_count > request_count:
        raise ValueError("El conteo de errores no es válido")

    error_rate = error_count * 100.0 / request_count
    p90_by_route = {
        route: percentile_90(values)
        for route, values in latencies_by_route.items()
    }

    failures = []
    if error_rate > MAX_ERROR_RATE_PERCENT:
        failures.append(
            "tasa de errores {:.2f}% supera el máximo de {:.2f}%".format(
                error_rate,
                MAX_ERROR_RATE_PERCENT,
            )
        )
    for route, p90 in p90_by_route.items():
        if p90 > MAX_P90_MS:
            failures.append(
                "p90 de {} ({:.2f} ms) supera {} ms".format(
                    route,
                    p90,
                    MAX_P90_MS,
                )
            )

    return {
        "request_count": request_count,
        "error_count": error_count,
        "error_rate": error_rate,
        "p90_by_route": p90_by_route,
        "failures": failures,
    }


def append_github_summary(scenario, expected_limit, metrics):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return

    status = "FALLÓ" if metrics["failures"] else "APROBADO"
    lines = [
        "### Evaluación de aplicación: {}".format(scenario),
        "",
        "- Resultado: **{}**".format(status),
        "- Límite esperado: {} pedidos".format(expected_limit),
        "- Solicitudes: {} ({} por ruta)".format(
            metrics["request_count"],
            REQUESTS_PER_ENDPOINT,
        ),
        "- Errores: {}/{} ({:.2f}%; máximo {:.2f}%)".format(
            metrics["error_count"],
            metrics["request_count"],
            metrics["error_rate"],
            MAX_ERROR_RATE_PERCENT,
        ),
    ]
    for route, p90 in metrics["p90_by_route"].items():
        lines.append(
            "- p90 `{}`: {:.2f} ms (máximo {:.0f} ms)".format(
                route,
                p90,
                MAX_P90_MS,
            )
        )
    if metrics["failures"]:
        lines.extend(["", "Incumplimientos:"])
        lines.extend("- {}".format(failure) for failure in metrics["failures"])

    with open(summary_path, "a", encoding="utf-8") as summary:
        summary.write("\n".join(lines) + "\n")


def run_scenario(base_url, expected_limit, scenario):
    latencies_by_route = {route: [] for route in ROUTES}
    error_count = 0
    total_requests = REQUESTS_PER_ENDPOINT * len(ROUTES)

    print(
        "Escenario {}: {} solicitudes por ruta ({} en total); "
        "límite esperado {}.".format(
            scenario,
            REQUESTS_PER_ENDPOINT,
            total_requests,
            expected_limit,
        )
    )

    for route in ROUTES:
        for number in range(1, REQUESTS_PER_ENDPOINT + 1):
            started = time.perf_counter()
            status, body, request_error = request_route(base_url, route)
            elapsed_ms = (time.perf_counter() - started) * 1000
            latencies_by_route[route].append(elapsed_ms)

            error = request_error or validate_response(
                route,
                status,
                body,
                expected_limit,
            )
            if error:
                error_count += 1
                print(
                    "ERROR {} solicitud {}/{}: {}".format(
                        route,
                        number,
                        REQUESTS_PER_ENDPOINT,
                        error,
                    ),
                    file=sys.stderr,
                )

    metrics = assess_metrics(latencies_by_route, error_count)
    print(
        "Errores: {}/{} ({:.2f}%; máximo {:.2f}%).".format(
            metrics["error_count"],
            metrics["request_count"],
            metrics["error_rate"],
            MAX_ERROR_RATE_PERCENT,
        )
    )
    for route, p90 in metrics["p90_by_route"].items():
        print(
            "p90 {}: {:.2f} ms (máximo {:.0f} ms).".format(
                route,
                p90,
                MAX_P90_MS,
            )
        )

    append_github_summary(scenario, expected_limit, metrics)
    for failure in metrics["failures"]:
        print("FALLO: {}".format(failure), file=sys.stderr)

    return 1 if metrics["failures"] else 0


def main():
    parser = argparse.ArgumentParser(
        description="Evalúa disponibilidad, funcionalidad y latencia HTTP."
    )
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--expected-limit", required=True, type=int)
    parser.add_argument("--scenario", required=True)
    args = parser.parse_args()

    if args.expected_limit < 0:
        parser.error("--expected-limit no puede ser negativo")

    return run_scenario(args.base_url, args.expected_limit, args.scenario)


if __name__ == "__main__":
    sys.exit(main())
