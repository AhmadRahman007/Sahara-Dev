import { NextRequest, NextResponse } from 'next/server';

const OLLAMA_BASE_URL = process.env.OLLAMA_BASE_URL || 'http://203.124.40.57:11434';
const OLLAMA_MODEL = process.env.OLLAMA_MODEL || 'qwen3.6:latest';

export async function POST(req: NextRequest) {
  try {
    const body = await req.json();
    const { messages, userFinancialData } = body;

    if (!messages || !Array.isArray(messages) || messages.length === 0) {
      return NextResponse.json(
        { error: 'Invalid messages format' },
        { status: 400 }
      );
    }

    // Build system prompt
    const systemPrompt = `You are SAHARA Tax AI, an expert tax consultant specializing in Pakistani tax law and financial planning.

YOUR EXPERTISE:
- Pakistani Income Tax Ordinance 2001
- FBR (Federal Board of Revenue) regulations
- Tax-saving strategies and legal deductions
- Financial planning and tax optimization
- Banking schemes with tax benefits

USER'S FINANCIAL CONTEXT:
${userFinancialData && userFinancialData.length > 0 
  ? `The user has uploaded ${userFinancialData.length} salary document(s):
${userFinancialData.map((d: any) => `- ${d.month}: Salary PKR ${d.salary}, Employee: ${d.employeeName}`).join('\n')}`
  : "No financial documents uploaded yet."}

GUIDELINES:
1. Answer ONLY tax and finance-related questions about Pakistan
2. If asked non-tax questions, politely redirect to tax topics
3. Use the user's salary data for personalized advice
4. Suggest specific legal deductions and exemptions
5. Be clear, concise, and actionable
6. Cite relevant tax law sections when applicable (e.g., Section 60)

RESTRICTIONS:
- Do NOT provide medical or unrelated advice
- Do NOT encourage tax evasion (only legal optimization)

Response format: Be professional but conversational. Use bullet points when listing multiple items.`;

    // Build Ollama messages format
    const ollamaMessages = [
      {
        role: 'system',
        content: systemPrompt
      },
      ...messages.map((msg: any) => ({
        role: msg.role === 'assistant' ? 'assistant' : 'user',
        content: msg.content
      }))
    ];

    console.log('Sending request to Ollama at:', OLLAMA_BASE_URL);
    console.log('Using model:', OLLAMA_MODEL);

    // Call Ollama API
    const response = await fetch(`${OLLAMA_BASE_URL}/api/chat`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        model: OLLAMA_MODEL,
        messages: ollamaMessages,
        stream: false,
      }),
    });

    if (!response.ok) {
      const errorText = await response.text();
      console.error('Ollama API error:', errorText);
      throw new Error(`Ollama API returned ${response.status}: ${errorText}`);
    }

    const data = await response.json();
    console.log('Ollama response received');

    if (!data.message || !data.message.content) {
      throw new Error('Invalid response format from Ollama');
    }

    return NextResponse.json({ 
      message: data.message.content,
    });

  } catch (error: any) {
    console.error('Chat API error:', error);
    console.error('Error details:', {
      message: error.message,
      stack: error.stack,
    });

    return NextResponse.json(
      { 
        error: error.message || 'Failed to get response from Ollama',
        details: 'Please check if Ollama server is running and accessible.'
      },
      { status: 500 }
    );
  }
}