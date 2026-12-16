// Department picker for the Staff and Employee forms. The list is kept under
// HR → Settings (backend hrm.HRSettings.departments, GET hrm/departments/).
// A department saved before the list existed stays selectable.
import React, { useEffect, useState } from "react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import HrService from "@/services/api/HrService";

const NONE = "__none__";

export default function DepartmentSelect({ id, value, onChange, className = "" }) {
  const [departments, setDepartments] = useState([]);
  useEffect(() => {
    HrService.departments().then((r) => setDepartments(r.departments || [])).catch(() => setDepartments([]));
  }, []);
  const options = value && !departments.includes(value) ? [...departments, value] : departments;
  return (
    <Select value={value || NONE} onValueChange={(v) => onChange(v === NONE ? "" : v)}>
      <SelectTrigger id={id} className={className}>
        <SelectValue placeholder="Choose a department" />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={NONE}><span className="text-muted-foreground">No department</span></SelectItem>
        {options.map((d) => <SelectItem key={d} value={d}>{d}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}
