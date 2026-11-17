import { ResultsClient } from "@/components/results/ResultsClient";
import { MOCK_RESULTS } from "@/lib/mock/results";

export default function ResultsPage() {
  return <ResultsClient products={MOCK_RESULTS} />;
}
