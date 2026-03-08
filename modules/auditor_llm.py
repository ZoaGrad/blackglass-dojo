import os
import json
import openai

class ConstitutionAuditor:
    """
    Tier 2 Auditor: Uses the LLM Constitution to evaluate the proposed strategy.
    """
    def __init__(self, constitution_path='../blackglass-variance-core/prompts/auditor_constitution.txt'):
        self.constitution_text = "IDENTITY: You are the SENTINEL AUDITOR...\n(Fallback constitution)"
        
        # Resolve path
        resolved_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', constitution_path))
        if os.path.exists(resolved_path):
            with open(resolved_path, 'r') as f:
                self.constitution_text = f.read()
        elif os.path.exists(constitution_path):
            with open(constitution_path, 'r') as f:
                self.constitution_text = f.read()
        else:
            print(f"[AUDITOR LLM] WARNING: Constitution file not found at {resolved_path}, using minimal fallback.")

        # Default to standard OpenAI API if key exists, else mock or use Mercury
        self.api_key = os.getenv("OPENAI_API_KEY", "")
        self.client = None
        if self.api_key:
            try:
                self.client = openai.OpenAI(api_key=self.api_key)
            except AttributeError:
                openai.api_key = self.api_key
                self.client = "legacy"

    def evaluate_strategy(self, strategy: dict) -> dict:
        """
        Evaluates a trading strategy against the constitution.
        Returns a dictionary with 'score', 'status', 'kill_reason', and 'optimization_suggestion'.
        """
        if not self.client:
            # Mock evaluation if no API key is present so evolution can continue
            print("[AUDITOR LLM] No API key found. Mocking LLM Constitution Audit.")
            return {
                "score": 85 if strategy.get('aggression', 0.5) < 0.8 else 0,
                "status": "APPROVED" if strategy.get('aggression', 0.5) < 0.8 else "REJECTED",
                "kill_reason": "Aggression too high" if strategy.get('aggression', 0.5) >= 0.8 else "",
                "optimization_suggestion": "None"
            }

        prompt = f"""
        {self.constitution_text}
        
        STRATEGY TO EVALUATE:
        {json.dumps(strategy, indent=2)}
        
        Respond ONLY with a valid JSON object matching the requested OUTPUT structure.
        """

        try:
            if self.client == "legacy":
                response = openai.ChatCompletion.create(
                    model="mercury-2",
                    messages=[
                        {"role": "system", "content": "You are a JSON-only response bot."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.1
                )
                result_text = response['choices'][0]['message']['content']
            else:
                response = self.client.chat.completions.create(
                    model="mercury-2",  # or whichever is preferred
                    messages=[
                        {"role": "system", "content": "You are a JSON-only response bot."},
                        {"role": "user", "content": prompt}
                    ],
                    response_format={ "type": "json_object" },
                    temperature=0.1
                )
                result_text = response.choices[0].message.content
                
            return json.loads(result_text)
        except Exception as e:
            try:
                error_str = repr(e)
            except:
                error_str = "Unknown Error"
            print(f"[AUDITOR LLM] Evaluation failed: {error_str}")
            return {
                "score": 0,
                "status": "REJECTED",
                "kill_reason": f"Audit Error: {error_str}",
                "optimization_suggestion": ""
            }
