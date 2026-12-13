import { useEffect, useState } from "react";
import apiClient from "@/services/api/apiClient";

/* Settings → Clients → Client registration: what the client form asks for.
   `levels` are the country's address levels ([{ key, label }]), empty where it uses city and town. */
export default function useRegistrationSettings() {
  const [data, setData] = useState({ fields: [], hidden: [], employment_types: null, address_levels: [], account_types: [] });
  useEffect(() => {
    apiClient.get("settings/required-client-fields/").then((r) => setData(r.data)).catch(() => {});
  }, []);
  return {
    required: (key) => data.fields.includes(key),
    show: (key) => !(data.hidden || []).includes(key),
    levels: data.address_levels || [],
    accountTypes: data.account_types || [],           // none = the form doesn't ask
    employmentTypes: data.employment_types || null,   // null = all
  };
}
