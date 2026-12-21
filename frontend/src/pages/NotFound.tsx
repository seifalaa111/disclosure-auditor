import { Link } from "react-router";
import { PageHead } from "../components/Shell";

export function NotFound() {
  return (
    <>
      <PageHead title="Page not found" />
      <p className="px-6 py-6 text-ink-600">
        There is nothing at this address. <Link to="/">Go to the desk</Link>.
      </p>
    </>
  );
}
