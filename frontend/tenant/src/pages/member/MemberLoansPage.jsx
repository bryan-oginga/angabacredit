import { Link } from 'react-router-dom';
import MemberPortalService from '@/services/api/MemberPortalService';
import { Empty, LoadError, Loading, PageTitle, useLoad } from '@/portal/ui';
import { LoanTable } from '@/portal/loans';

const loadLoans = async () => {
  const data = await MemberPortalService.listMyLoans();
  return Array.isArray(data) ? data : [];
};

export default function MemberLoansPage() {
  const { data, error, load } = useLoad(loadLoans);
  return (
    <>
      <PageTitle title="My loans" action={<Link to="/member/apply" className="cp-btn">Apply for a loan</Link>}>Every loan you have applied for.</PageTitle>
      {error ? <LoadError error={error} retry={load} />
        : !data ? <Loading />
        : data.length ? <section className="cp-card !p-0"><LoanTable loans={data} /></section>
        : <Empty>You have no loans yet.</Empty>}
    </>
  );
}
