// Makes server/geodacat/search/places.tsv.gz, the place names for searching near a town.
// Run from the web folder: node ../scripts/make_places.mjs
// Data: GeoNames (https://www.geonames.org), CC BY 4.0, through the npm package all-the-cities.
import { createRequire } from "node:module";
import { writeFileSync } from "node:fs";
import { gzipSync } from "node:zlib";

const cities = createRequire(`${process.cwd()}/`)("all-the-cities");
const SMALLEST = 2000; // inhabitants
const clean = (text) => text.replaceAll(/[\t\n]/g, " ").trim();

// Large cities whose local name the data does not have.
const LOCAL = {
  "PT Lisbon": "Lisboa", "ES Seville": "Sevilla", "ES Zaragoza": "Saragoça", "ES A Coruña": "Corunha",
  "IT Rome": "Roma", "IT Milan": "Milano", "IT Naples": "Napoli", "IT Turin": "Torino",
  "IT Florence": "Firenze", "IT Venice": "Venezia", "IT Genoa": "Genova", "DE Munich": "München",
  "DE Cologne": "Köln", "DE Nuremberg": "Nürnberg", "AT Vienna": "Wien", "CH Geneva": "Genève",
  "CH Zürich": "Zurich", "BE Brussels": "Bruxelles", "BE Antwerp": "Antwerpen", "BE Ghent": "Gent",
  "NL The Hague": "Den Haag", "DK Copenhagen": "København", "SE Gothenburg": "Göteborg",
  "CZ Prague": "Praha", "PL Warsaw": "Warszawa", "PL Kraków": "Cracow", "RO Bucharest": "București",
  "GR Athens": "Athina", "RS Belgrade": "Beograd", "RU Moscow": "Moskva", "UA Kyiv": "Kiev",
  "TR Istanbul": "İstanbul", "EG Cairo": "Al Qahirah", "MA Marrakesh": "Marrakech",
  "CN Beijing": "Peking", "IN Mumbai": "Bombay", "IN Kolkata": "Calcutta", "IN Chennai": "Madras",
  "VN Ho Chi Minh City": "Saigon", "FI Helsinki": "Helsingfors", "CU Havana": "La Habana",
  "MX Mexico City": "Ciudad de México", "LU Luxembourg": "Lëtzebuerg",
};
const missing = new Set(Object.keys(LOCAL));

const rows = cities
  .filter((city) => city.population >= SMALLEST || /^PPL(A|C)/.test(city.featureCode))
  // Districts of large cities have the code PPLX. They only clutter the suggestions.
  .filter((city) => city.featureCode !== "PPLX")
  .sort((a, b) => b.population - a.population)
  .map((city) => {
    const [lon, lat] = city.loc.coordinates;
    const key = `${city.country} ${city.name}`;
    const local = missing.delete(key) ? LOCAL[key] : "";
    const other = local || (city.altName && city.altName !== city.name ? clean(city.altName) : "");
    return [clean(city.name), other, city.country, lat.toFixed(4), lon.toFixed(4)].join("\t");
  });
const target = "../server/geodacat/search/places.tsv.gz";
writeFileSync(target, gzipSync(Buffer.from(`${rows.join("\n")}\n`), { level: 9 }));
console.log(`${rows.length} places; not in the data: ${[...missing].join(", ") || "none"}`);
