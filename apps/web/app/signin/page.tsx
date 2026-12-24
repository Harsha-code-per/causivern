import type { Metadata } from "next";
import { AccountPage, type AccountSearch } from "../../components/AccountPage";

export const metadata: Metadata = { title: "Sign in | Causivern" };

export default function Page({ searchParams }: { searchParams: AccountSearch }) {
  return <AccountPage action="signin" search={searchParams} />;
}
