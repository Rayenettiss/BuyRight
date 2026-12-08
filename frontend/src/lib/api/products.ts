import { api } from "@/lib/api/client";
import type { components } from "@/types/api";
import { isApiError, networkError, toApiError } from "@/lib/api/errors";
import type {
  ApiProductSort,
  ProductDetail,
  ProductListPage,
  ProductVerdict,
} from "@/types/products";
import type { VerdictStatus } from "@/types/products";

export interface ProductListParams {
  page: number;
  page_size: number;
  category_id?: number;
  shop_id?: number;
  verdict?: ProductVerdict[];
  has_verdict?: boolean;
  search?: string;
  sort?: ApiProductSort;
}

export const productQueryKeys = {
  lists: ["products", "list"] as const,
  list: (params: ProductListParams) => ["products", "list", params] as const,
  counts: ["products", "counts"] as const,
};

export type ProductVerdictCounts = Record<VerdictStatus | "no-verdict", number>;

export async function getProducts(params: ProductListParams): Promise<ProductListPage> {
  try {
    const { data, error, response } = await api.GET("/api/v1/products", {
      params: { query: params },
    });

    if (error) throw toApiError(error, response.status);
    if (!data) throw networkError();
    return data;
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}

export async function getProductVerdictCounts(): Promise<ProductVerdictCounts> {
  const baseParams = { page: 1, page_size: 1, sort: "verdict" as const };
  const [fits, stretch, over, noVerdict] = await Promise.all([
    getProducts({ ...baseParams, verdict: ["in_budget"] }),
    getProducts({ ...baseParams, verdict: ["stretch"] }),
    getProducts({ ...baseParams, verdict: ["over_budget"] }),
    getProducts({ ...baseParams, has_verdict: false }),
  ]);

  return {
    fits: fits.total,
    stretch: stretch.total,
    over: over.total,
    "no-verdict": noVerdict.total,
  };
}

export async function getProductDetail(productId: number): Promise<ProductDetail> {
  try {
    const { data, error, response } = await api.GET(
      "/api/v1/products/{product_id}",
      { params: { path: { product_id: productId } } },
    );

    if (error) throw toApiError(error, response.status);
    if (!data) throw networkError();
    return data;
  } catch (error) {
    if (isApiError(error)) throw error;
    throw networkError();
  }
}
