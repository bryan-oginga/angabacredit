import React from "react";
import CompactConfigPage from "./CompactConfig";
import SMSConfigModal from "./SMSConfigModal";
import SMSService from "@/services/api/SMSService";
import { MessageSquare, Settings, Send } from "lucide-react";

const SMSConfig = () => {
  const sections = [
    {
      icon: Settings,
      title: "Provider Information",
      fields: [
        { key: "provider_name", label: "Provider Name", bold: true },
        { key: "username",      label: "Username" },
        { key: "sender_id",     label: "Sender ID" },
      ],
    },
    {
      icon: Send,
      title: "API Configuration",
      fields: [
        { key: "api_endpoint", label: "API Endpoint" },
        {
          key: "callback_url",
          label: "Callback URL",
          render: (v) => v || "Not set",
        },
      ],
    },
  ];

  return (
    <CompactConfigPage
      title="SMS Gateway"
      Icon={MessageSquare}
      serviceName="SMS"
      Service={SMSService}
      Modal={SMSConfigModal}
      sections={sections}
      emptyMessage="Set up your SMS gateway credentials to enable branded messaging and notifications."
    />
  );
};

export default SMSConfig;
