import type { ProductResult } from "@/types/products";

/**
 * TEMPORARY M5-07 fixture. These demo products and verdicts are not API data
 * and do not represent a recommendation or financial calculation.
 */
export const MOCK_RESULTS: ProductResult[] = [
  {
    id: "demo-novabook-14",
    name: "Ordinateur portable NovaBook 14 (démo)",
    brand: "NovaTech",
    imageUrl: null,
    price: 1899,
    currency: "TND",
    shopName: "Boutique démo · Tunis",
    verdict: "fits",
    detailHref: "/products/demo-novabook-14",
  },
  {
    id: "demo-atlas-x",
    name: "Smartphone Atlas X (démo)",
    brand: "Atlas",
    imageUrl: null,
    price: 1249,
    currency: "TND",
    shopName: "Boutique démo · Sfax",
    verdict: "stretch",
    detailHref: "/products/demo-atlas-x",
  },
  {
    id: "demo-lumi-55",
    name: "Téléviseur Lumi 55 QLED (démo)",
    brand: "Lumi",
    imageUrl: null,
    price: 2799,
    currency: "TND",
    shopName: "Boutique démo · Tunis",
    verdict: "over",
    detailHref: "/products/demo-lumi-55",
  },
  {
    id: "demo-pulse-headphones",
    name: "Casque audio Pulse (démo)",
    brand: "Pulse",
    imageUrl: null,
    price: 289,
    currency: "TND",
    shopName: "Boutique démo · Sousse",
    verdict: "fits",
    detailHref: "/products/demo-pulse-headphones",
  },
  {
    id: "demo-homelab-300",
    name: "Réfrigérateur Home 300 (démo)",
    brand: "HomeLab",
    imageUrl: null,
    price: 1699,
    currency: "TND",
    shopName: "Boutique démo · Nabeul",
    verdict: "stretch",
    detailHref: "/products/demo-homelab-300",
  },
  {
    id: "demo-orbit-console",
    name: "Console de jeux Orbit (démo)",
    brand: "Orbit",
    imageUrl: null,
    price: 2199,
    currency: "TND",
    shopName: "Boutique démo · Tunis",
    verdict: "over",
    detailHref: "/products/demo-orbit-console",
  },
];
