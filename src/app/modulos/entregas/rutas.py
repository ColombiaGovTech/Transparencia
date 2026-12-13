from ...nucleo.lectura import router_de_lectura

router = router_de_lectura(
    "entregas", {"programas": "programa", "jornadas": "jornada", "entregas": "entrega"}
)
