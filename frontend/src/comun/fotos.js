// Fotografías reales de comercio y calles de Cali, Pereira y Manizales, todas de Wikimedia Commons
// con licencia CC BY o CC BY-SA. Cada una se sirve en WebP a 800 y 1.600 px desde public/fotos/ y
// lleva su crédito completo en public/fotos/CREDITOS.md. El pie se arma con estos campos: qué,
// dónde, autor y licencia; `titulo`, opcional, es el título de la obra cuando su licencia lo pide;
// `posicion`, opcional, fija el encuadre del recorte (object-position).
// Ninguna muestra una persona reconocible en primer plano.
const BASE = `${import.meta.env?.BASE_URL ?? "/"}fotos/`;

function foto(id, datos) {
  return { id, src: `${BASE}${id}-1600.webp`, srcPequena: `${BASE}${id}-800.webp`, ...datos };
}

export const FOTOS = {
  caliChontaduroCarreta: foto("cali-chontaduro-carreta", {
    alt: "Carreta de venta de chontaduro cargada de racimos rojos en una esquina de Cali.",
    que: "Venta de chontaduro en temporada",
    donde: "Cali",
    autor: "ElizabethJamesBishop",
    licencia: "CC BY-SA 4.0",
    licenciaUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    origen: "https://commons.wikimedia.org/wiki/File:Temporada_de_Chontaduro_en_Cali.jpg",
  }),
  caliGaleriaAlameda: foto("cali-galeria-alameda", {
    alt: "Puesto de comida del Pacífico con aviso iluminado dentro de la Galería Alameda.",
    que: "Restaurante de comida del Pacífico",
    donde: "Galería Alameda, Cali",
    autor: "ProtoplasmaKid",
    licencia: "CC BY 4.0",
    licenciaUrl: "https://creativecommons.org/licenses/by/4.0/",
    origen: "https://commons.wikimedia.org/wiki/File:Restaurante_Basilia_Valle_Pacifico_01.jpg",
  }),
  caliChontaduroBandeja: foto("cali-chontaduro-bandeja", {
    alt: "Bandeja verde llena de chontaduros en un puesto callejero.",
    que: "Puesto de chontaduro",
    donde: "frente a la Ermita, Cali",
    autor: "ProtoplasmaKid",
    licencia: "CC BY-SA 4.0",
    licenciaUrl: "https://creativecommons.org/licenses/by-sa/4.0/",
    origen: "https://commons.wikimedia.org/wiki/File:Puesto_de_chontaduro_en_Cali_02.jpg",
    posicion: "30% 20%",
  }),
  manizalesMercado: foto("manizales-mercado", {
    alt: "Pepinos de agua morados y verdes en el puesto de un mercado.",
    que: "Pepino de agua en un puesto de mercado",
    donde: "Manizales",
    autor: "Michael Hermann",
    licencia: "CC BY-SA 3.0",
    licenciaUrl: "https://creativecommons.org/licenses/by-sa/3.0/",
    origen: "https://commons.wikimedia.org/wiki/File:Mercado_Manizales_Pepino_de_agua_(Solanum_muricatum).JPG",
  }),
  manizalesCentro: foto("manizales-centro", {
    alt: "Calle del centro de Manizales con edificios republicanos y transeúntes.",
    que: "Calle cerca de la plaza de Bolívar",
    donde: "Manizales",
    autor: "Lombana",
    licencia: "CC BY-SA 3.0",
    licenciaUrl: "https://creativecommons.org/licenses/by-sa/3.0/",
    origen: "https://commons.wikimedia.org/wiki/File:Manizales-street.jpg",
  }),
  pereiraPlazaBolivar: foto("pereira-plaza-bolivar", {
    alt: "Plaza de Bolívar de Pereira con la escultura del Bolívar desnudo, la catedral y gente en la plaza.",
    que: "Plaza de Bolívar con el Bolívar desnudo y la catedral",
    donde: "Pereira",
    titulo: "Plaza-bolivar",
    autor: "getruve",
    licencia: "CC BY 2.0",
    licenciaUrl: "https://creativecommons.org/licenses/by/2.0/",
    origen: "https://commons.wikimedia.org/wiki/File:Plaza-bolivar.jpg",
    posicion: "20% 45%",
  }),
};
