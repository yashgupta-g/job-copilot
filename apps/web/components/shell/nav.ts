import { AddressBook, Briefcase, Buildings, PaperPlaneTilt, SquaresFour, type Icon } from "@phosphor-icons/react";

export type NavItem = { label: string; href: string; icon: Icon; soon?: boolean };

export const NAV_ITEMS: NavItem[] = [
  { label: "Overview", href: "/", icon: SquaresFour },
  { label: "Jobs", href: "/jobs", icon: Briefcase },
  { label: "Companies", href: "/companies", icon: Buildings },
  { label: "Contacts", href: "/contacts", icon: AddressBook },
];

export const SOON_ITEMS: NavItem[] = [
  { label: "Applications", href: "#", icon: PaperPlaneTilt, soon: true },
];

export function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(href + "/");
}
