import { useState } from "react";
import { useNavigate } from "react-router-dom";
import GroupService from "@/services/api/GroupService";
import { UsersRound } from "lucide-react";
import { Box, GroupForm, errText } from "./groupUi";

const AddGroup = () => {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const create = async (form) => {
    setBusy(true); setError(null);
    try {
      const group = await GroupService.create(form);
      navigate(`/groups/${group.id}`);
    } catch (err) {
      setError(errText(err, "Could not create the group."));
      setBusy(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto p-6 space-y-6">
      <div className="flex items-center gap-3">
        <UsersRound className="h-6 w-6 text-brand-primary dark:text-brand-secondary" />
        <div>
          <h1 className="text-2xl font-bold text-foreground tracking-tight">New group</h1>
          <p className="text-sm text-muted-foreground">Add the members on the next screen.</p>
        </div>
      </div>
      <Box title="Group details">
        <div className="p-5 space-y-4">
          <GroupForm onSubmit={create} submitLabel="Create group" submitIcon={UsersRound} busy={busy} />
          {error && <p className="text-sm text-destructive">{error}</p>}
        </div>
      </Box>
    </div>
  );
};

export default AddGroup;
