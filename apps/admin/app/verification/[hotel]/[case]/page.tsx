import { VerificationCase } from "@/Verification";

export const metadata = { title: "Verification case" };

export default async function Page({ params }: { params: Promise<{ hotel: string; case: string }> }) {
  const { hotel, case: caseId } = await params;
  return <VerificationCase hotelId={hotel} caseId={caseId} />;
}
