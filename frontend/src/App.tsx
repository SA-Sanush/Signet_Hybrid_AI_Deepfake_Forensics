import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Navbar } from "./components/Navbar";
import { BenchmarksPage } from "./pages/BenchmarksPage";
import { HistoryPage } from "./pages/HistoryPage";
import { StudioPage } from "./pages/StudioPage";
import { VerifyPage } from "./pages/VerifyPage";

export function App() {
  return (
    <BrowserRouter basename={import.meta.env.BASE_URL}>
      <div className="min-h-screen bg-canvas text-ink flex flex-col">
        <Navbar />
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 pt-10 pb-20 sm:px-6">
          <Routes>
            <Route path="/" element={<StudioPage />} />
            <Route path="/verify" element={<VerifyPage />} />
            <Route path="/benchmarks" element={<BenchmarksPage />} />
            <Route path="/history" element={<HistoryPage />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  );
}

export default App;
