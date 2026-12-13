export const loginUser = async (email, password) => {
   const response = await AuthService.login(email, password)
   return response
}