import { createBrowserRouter } from "react-router";
import { Layout } from "./components/Shell";
import { CompaniesPage, CompanyPage } from "./pages/Companies";
import { DeskPage } from "./pages/Desk";
import { EvidencePage } from "./pages/Evidence";
import { FilingPage, FilingsPage } from "./pages/Filings";
import { InvestigationPage, InvestigationsPage } from "./pages/Investigations";
import { NewInvestigationPage } from "./pages/NewInvestigation";
import { NotFound } from "./pages/NotFound";
import { ReviewQueuePage } from "./pages/ReviewQueue";
import { SettingsPage } from "./pages/Settings";

export const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <DeskPage /> },
      { path: "/companies", element: <CompaniesPage /> },
      { path: "/companies/:cik", element: <CompanyPage /> },
      { path: "/investigations", element: <InvestigationsPage /> },
      { path: "/investigations/new", element: <NewInvestigationPage /> },
      { path: "/investigations/:id", element: <InvestigationPage /> },
      { path: "/investigations/:id/findings/:fid", element: <EvidencePage /> },
      { path: "/review", element: <ReviewQueuePage /> },
      { path: "/filings", element: <FilingsPage /> },
      { path: "/filings/:accession", element: <FilingPage /> },
      { path: "/settings", element: <SettingsPage /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);
