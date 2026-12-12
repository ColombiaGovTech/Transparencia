from ...nucleo.lectura import router_de_lectura

router = router_de_lectura(
    "identidad",
    {
        "organizaciones": "organizacion",
        "usuarios": "usuario_organizacion",
        "entregadores": "entregador",
        "beneficiarios": "beneficiario",
    },
)
