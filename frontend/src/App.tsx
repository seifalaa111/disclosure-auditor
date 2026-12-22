import { lazy } from "react";
import { createBrowserRouter } from "react-router";
import { Layout } from "./components/Shell";

// Each screen is its own chunk: the shell loads first, a screen's code when it is opened.
const page = <K extends string>(load: () => Promise<Record<K, React.ComponentType>>, name: K) =>
  lazy(() => load().then((m) => ({ default: m[name] })));

const DeskPage = page(() => import("./pages/Desk"), "DeskPage");
const CompaniesPage = page(() => import("./pages/Companies"), "CompaniesPage");
const CompanyPage = page(() => import("./pages/Companies"), "CompanyPage");
const InvestigationsPage = page(() => import("./pages/Investigations"), "InvestigationsPage");
const InvestigationPage = page(() => import("./pages/Investigations"), "InvestigationPage");
const NewInvestigationPage = page(() => import("./pages/NewInvestigation"), "NewInvestigationPage");
const EvidencePage = page(() => import("./pages/Evidence"), "EvidencePage");
const ReviewQueuePage = page(() => import("./pages/ReviewQueue"), "ReviewQueuePage");
const FilingsPage = page(() => import("./pages/Filings"), "FilingsPage");
const FilingPage = page(() => import("./pages/Filings"), "FilingPage");
const SettingsPage = page(() => import("./pages/Settings"), "SettingsPage");
const NotFound = page(() => import("./pages/NotFound"), "NotFound");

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
