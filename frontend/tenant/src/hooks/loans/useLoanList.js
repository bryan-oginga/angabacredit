// import { useState, useEffect } from "react";
// import { LoanService } from "@/services/api/LoanService";

// const useLoanList = () => {
//     const [loanList, setLoanList] = useState([]);
//     const [loading, setLoading] = useState(false);
//     const [error, setError] = useState(null);

//     const fetchLoanList = async () => {
//         setLoading(true);
//         setError(null);
//         try {
//             const response = await LoanService.getLoanList();
//             setLoanList(response.data);
//         } catch (err) {
//             setError(err.message || "Something went wrong");
//         } finally {
//             setLoading(false);
//         }
//     };

//     useEffect(() => {
//         fetchLoanList();
//     }, []);

//     return { loanList, loading, error, fetchLoanList };
// };

// export default useLoanList;