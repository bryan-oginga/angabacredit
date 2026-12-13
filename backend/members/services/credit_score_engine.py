class CreditScoreEngine:
    MAX_SCORE = 850

    def calculate(self, member) -> int:
        score = 650
        if member.is_activated():
            score += 40
        return max(300, min(score, self.MAX_SCORE))
