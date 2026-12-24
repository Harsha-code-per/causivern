import type { Metadata } from "next";
import { AccountPage, type AccountSearch } from "../../components/AccountPage";

export const metadata: Metadata = { title: "Create an account | Causivern" };

export default function Page({ searchParams }: { searchParams: AccountSearch }) {
  return <AccountPage action="signup" search={searchParams} />;
}
