import { useParams } from "react-router-dom";
import StaffForm from "./components/StaffForm";

export default function UpdateStaff() {
  const { id } = useParams();
  return <StaffForm staffId={id} />;
}
