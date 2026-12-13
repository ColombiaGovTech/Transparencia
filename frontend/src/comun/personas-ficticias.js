// Personas ficticias de la semilla (src/app/datos_simulados/usuarios.json y la
// tabla del README, "Sesión simulada"). TODO es ficticio. Si la semilla cambia,
// `npm run probar` avisa: compara esta lista con el archivo de la semilla.
//
// Solo la usa sesion.js. Cuando el issue #12 traiga el inicio de sesión real,
// este archivo se borra junto con la pantalla de entrada simulada.
const ALCALDIA = "b595d26b-c236-58b1-baf0-af13cb3b461a";
const FUNDACION = "8437789b-be36-5c2e-8f74-1974fa1e3deb";

export const PERSONAS = [
  {
    id: "juan-comerciante",
    nombre: "Juan Comerciante",
    rol: "comerciante",
    usuarioId: "9779a7af-efa4-54cd-bfcc-594ab8a1234c",
    organizacionId: ALCALDIA,
    organizacion: "Alcaldía Ficticia de Cali",
  },
  {
    id: "entregador-uno",
    nombre: "Entregador Uno",
    rol: "entregador",
    usuarioId: "f48cb050-c165-58d8-b2a1-b86f69fffc3b",
    organizacionId: ALCALDIA,
    organizacion: "Alcaldía Ficticia de Cali",
  },
  {
    id: "analista-alcaldia",
    nombre: "Analista de la Alcaldía",
    rol: "entidad",
    usuarioId: "e0381089-5cca-5a3b-9a1f-aece60b587f6",
    organizacionId: ALCALDIA,
    organizacion: "Alcaldía Ficticia de Cali",
  },
  {
    id: "admin-alcaldia",
    nombre: "Administrador de la Alcaldía",
    rol: "admin",
    usuarioId: "68e45615-0412-5f7c-b9fa-0e88e6c0e4e0",
    organizacionId: ALCALDIA,
    organizacion: "Alcaldía Ficticia de Cali",
  },
  {
    id: "veedor-alcaldia",
    nombre: "Veedor de la Alcaldía",
    rol: "consulta",
    usuarioId: "3ce22fe8-041a-5211-9421-abd93971fb58",
    organizacionId: ALCALDIA,
    organizacion: "Alcaldía Ficticia de Cali",
  },
  {
    id: "analista-fundacion",
    nombre: "Analista de la Fundación",
    rol: "entidad",
    usuarioId: "b50b8d70-8574-5439-8ac8-191b34215405",
    organizacionId: FUNDACION,
    organizacion: "Fundación Esperanza Ficticia",
  },
];
