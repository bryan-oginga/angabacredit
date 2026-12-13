// "Next of kin / guarantor is already a client" — pick them and their name, phone(s), ID and
// address are copied into the next-of-kin form, and their photo (the server copies
// it when the form sends photo_from_member = member_id). A copy, not a link: staff
// can still edit any field, or pick another photo, before saving.
import React, { useState } from "react";
import { Loader2, UserCheck } from "lucide-react";
import { ClientPicker } from "@/components/commissions/ReferralFields";
import MemberService from "@/services/api/MemberService";

function addressOf(m) {
  if (m.address) return m.address;
  return [m.village, m.landmark, m.town, m.city, m.county].filter(Boolean).join(", ");
}

/**
 * onFill({ first_name, middle_name, last_name, full_name, phone_number, alt_phone, id_number, address, member_id, has_photo })
 * excludeId: the client being registered/edited (can't be their own next of kin or guarantor).
 */
export default function NextOfKinFromClient({ onFill, excludeId }) {
  const [picked, setPicked] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handlePick = async (client) => {
    setPicked(client);
    setError("");
    if (!client) return;
    setLoading(true);
    try {
      const m = await MemberService.getMemberDetail(client.id);
      onFill({
        first_name: m.first_name || "",
        middle_name: m.middle_name || "",
        last_name: m.last_name || "",
        full_name: m.full_name || client.name || "",
        phone_number: m.phone || client.phone || "",
        alt_phone: m.alt_phone || "",
        id_number: m.id_number || "",
        address: addressOf(m),
        member_id: client.id,
        has_photo: !!m.profile_picture,
      });
    } catch {
      setError("Couldn't load that client's details. Fill them in by hand.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-1.5">
      <p className="flex items-center gap-1.5 text-xs font-semibold text-muted-foreground">
        <UserCheck className="h-3.5 w-3.5 text-brand-primary dark:text-brand-secondary" />
        Already a client? Pick them to fill in their details
        {loading && <Loader2 className="h-3 w-3 animate-spin" />}
      </p>
      <ClientPicker value={picked} onChange={handlePick} excludeId={excludeId} />
      {error && <p className="text-xs text-red-600">{error}</p>}
    </div>
  );
}
