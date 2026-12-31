import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./style.css";

export const metadata: Metadata = {
  title: "MicroPlastic AI | Raman Analysis Studio",
  description: "Cartographie Raman des microplastiques et comparaison des modèles sur RaMPI",
};

export default function Layout({ children }: { children: ReactNode }) {
  return <html lang="fr"><body>{children}</body></html>;
}
