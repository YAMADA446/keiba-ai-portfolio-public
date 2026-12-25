import "./globals.css";

import { DemoBanner } from "@/components/DemoBanner";
import { Menu } from "@/components/Menu";

export const metadata = { title: "競馬予想" };
export default function L({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ja">
      <body>
        <header>
          <Menu />
        </header>
        <main>
          <DemoBanner />
          {children}
        </main>
      </body>
    </html>
  );
}
