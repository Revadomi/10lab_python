using System.Globalization;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;

internal static class Program
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping
    };

    public static int Main(string[] args)
    {
        CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
        CultureInfo.CurrentUICulture = CultureInfo.InvariantCulture;
        Console.OutputEncoding = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false);

        try
        {
            object result = Calculate(args);
            Console.WriteLine(JsonSerializer.Serialize(result, JsonOptions));
            return 0;
        }
        catch (Exception error)
        {
            string message = error.Message.Replace('\r', ' ').Replace('\n', ' ');
            Console.WriteLine(JsonSerializer.Serialize(new { error = message }, JsonOptions));
            return 1;
        }
    }

    private static object Calculate(string[] args)
    {
        const string usage =
            "Використання: calc <data_dir> stats <CC> | " +
            "calc <data_dir> change <CC> | calc <data_dir> top";

        if (args.Length < 2)
        {
            throw new ArgumentException($"Неправильні аргументи. {usage}");
        }

        string operation = args[1].ToLowerInvariant();
        bool needsCurrency = operation is "stats" or "change";
        if (operation != "top" && !needsCurrency)
        {
            throw new ArgumentException($"Невідома команда. {usage}");
        }

        if ((operation == "top" && args.Length != 2) ||
            (needsCurrency && args.Length != 3))
        {
            throw new ArgumentException($"Неправильні аргументи. {usage}");
        }

        string currency = needsCurrency ? args[2].Trim().ToUpperInvariant() : "";
        if (needsCurrency && currency.Length == 0)
        {
            throw new ArgumentException("Не вказано код валюти.");
        }

        string dataDirectory = args[0];
        if (!Directory.Exists(dataDirectory))
        {
            throw new DirectoryNotFoundException("Папка з даними не існує.");
        }

        var files = new List<(DateOnly Date, string Path)>();
        foreach (string path in Directory.EnumerateFiles(dataDirectory, "rates_*.json"))
        {
            string name = Path.GetFileNameWithoutExtension(path);
            string dateText = name["rates_".Length..];
            // Дату для розрахунків беремо з назви файла.
            if (DateOnly.TryParseExact(
                dateText,
                "yyyy-MM-dd",
                CultureInfo.InvariantCulture,
                DateTimeStyles.None,
                out DateOnly fileDate))
            {
                files.Add((fileDate, path));
            }
        }

        if (files.Count == 0)
        {
            throw new InvalidOperationException(
                "У папці даних немає файлів rates_YYYY-MM-DD.json.");
        }

        files.Sort((left, right) => left.Date.CompareTo(right.Date));
        var rates = new List<(DateOnly Date, string Currency, double Value)>();
        foreach ((DateOnly fileDate, string path) in files)
        {
            foreach ((string code, double value) in ReadRates(path))
            {
                rates.Add((fileDate, code, value));
            }
        }

        return operation switch
        {
            "stats" => GetStatistics(rates, currency),
            "change" => GetCurrencyChange(rates, currency),
            "top" => GetTopChanges(rates, files),
            _ => throw new ArgumentException($"Невідома команда. {usage}")
        };
    }

    private static List<(string Currency, double Value)> ReadRates(string path)
    {
        JsonDocument document;
        try
        {
            document = JsonDocument.Parse(File.ReadAllBytes(path));
        }
        catch (JsonException error)
        {
            throw new InvalidDataException(
                $"Пошкоджений JSON у файлі {Path.GetFileName(path)}: {error.Message}");
        }
        catch (IOException error)
        {
            throw new InvalidDataException(
                $"Не вдалося прочитати файл {Path.GetFileName(path)}: {error.Message}");
        }
        catch (UnauthorizedAccessException error)
        {
            throw new InvalidDataException(
                $"Немає доступу до файлу {Path.GetFileName(path)}: {error.Message}");
        }

        using (document)
        {
            if (document.RootElement.ValueKind != JsonValueKind.Array)
            {
                throw new InvalidDataException(
                    $"Файл {Path.GetFileName(path)} має містити JSON-масив курсів.");
            }

            var result = new List<(string Currency, double Value)>();
            foreach (JsonElement item in document.RootElement.EnumerateArray())
            {
                if (item.ValueKind != JsonValueKind.Object ||
                    !item.TryGetProperty("cc", out JsonElement codeElement) ||
                    codeElement.ValueKind != JsonValueKind.String ||
                    !item.TryGetProperty("rate", out JsonElement rateElement) ||
                    rateElement.ValueKind != JsonValueKind.Number ||
                    !rateElement.TryGetDouble(out double rate) ||
                    !double.IsFinite(rate))
                {
                    throw new InvalidDataException(
                        $"Некоректний запис курсу у файлі {Path.GetFileName(path)}.");
                }

                string code = codeElement.GetString()?.Trim().ToUpperInvariant() ?? "";
                if (code.Length == 0)
                {
                    throw new InvalidDataException(
                        $"У файлі {Path.GetFileName(path)} є запис без коду валюти.");
                }

                result.Add((code, rate));
            }

            return result;
        }
    }

    private static object GetStatistics(
        List<(DateOnly Date, string Currency, double Value)> rates,
        string currency)
    {
        var observations = rates
            .Where(item => item.Currency == currency)
            .OrderBy(item => item.Date)
            .ToList();

        if (observations.Count == 0)
        {
            throw new InvalidOperationException($"Для валюти {currency} немає даних.");
        }

        var minimum = observations
            .OrderBy(item => item.Value)
            .ThenBy(item => item.Date)
            .First();
        var maximum = observations
            .OrderByDescending(item => item.Value)
            .ThenBy(item => item.Date)
            .First();

        return new
        {
            cc = currency,
            days = observations.Select(item => item.Date).Distinct().Count(),
            avg = RoundResult(observations.Average(item => item.Value)),
            min = RoundResult(minimum.Value),
            max = RoundResult(maximum.Value),
            min_date = FormatDate(minimum.Date),
            max_date = FormatDate(maximum.Date)
        };
    }

    private static object GetCurrencyChange(
        List<(DateOnly Date, string Currency, double Value)> rates,
        string currency)
    {
        var observations = rates
            .Where(item => item.Currency == currency)
            .OrderBy(item => item.Date)
            .ToList();

        if (observations.Count == 0)
        {
            throw new InvalidOperationException($"Для валюти {currency} немає даних.");
        }

        if (observations.Select(item => item.Date).Distinct().Count() < 2)
        {
            throw new InvalidOperationException(
                $"Для валюти {currency} потрібно щонайменше дві дати з курсом.");
        }

        var first = observations[0];
        var last = observations[^1];
        if (first.Value == 0)
        {
            throw new DivideByZeroException(
                $"Неможливо обчислити зміну для {currency}: початковий курс дорівнює нулю.");
        }

        double change = (last.Value - first.Value) / first.Value * 100;
        return new
        {
            cc = currency,
            from_date = FormatDate(first.Date),
            to_date = FormatDate(last.Date),
            from_rate = RoundResult(first.Value),
            to_rate = RoundResult(last.Value),
            change_pct = RoundResult(change)
        };
    }

    private static object GetTopChanges(
        List<(DateOnly Date, string Currency, double Value)> rates,
        List<(DateOnly Date, string Path)> files)
    {
        if (files.Count < 2)
        {
            throw new InvalidOperationException(
                "Для порівняння потрібні щонайменше дві дати з даними.");
        }

        DateOnly firstDate = files[0].Date;
        DateOnly lastDate = files[^1].Date;
        var firstRates = RatesOnDate(rates, firstDate);
        var lastRates = RatesOnDate(rates, lastDate);
        var changes = new List<(string Currency, double Change)>();

        // Порівнюємо лише валюти, присутні на обох крайніх датах.
        foreach ((string currency, double firstRate) in firstRates)
        {
            if (!lastRates.TryGetValue(currency, out double lastRate))
            {
                continue;
            }

            if (firstRate == 0)
            {
                throw new DivideByZeroException(
                    $"Неможливо обчислити зміну для {currency}: початковий курс дорівнює нулю.");
            }

            changes.Add((currency, (lastRate - firstRate) / firstRate * 100));
        }

        var growth = changes
            .Where(item => item.Change > 0)
            .OrderByDescending(item => item.Change)
            .ThenBy(item => item.Currency, StringComparer.Ordinal)
            .Take(5)
            .Select(item => new
            {
                cc = item.Currency,
                change_pct = RoundResult(item.Change)
            })
            .ToArray();

        var fall = changes
            .Where(item => item.Change < 0)
            .OrderBy(item => item.Change)
            .ThenBy(item => item.Currency, StringComparer.Ordinal)
            .Take(5)
            .Select(item => new
            {
                cc = item.Currency,
                change_pct = RoundResult(item.Change)
            })
            .ToArray();

        return new
        {
            from_date = FormatDate(firstDate),
            to_date = FormatDate(lastDate),
            growth,
            fall
        };
    }

    private static Dictionary<string, double> RatesOnDate(
        List<(DateOnly Date, string Currency, double Value)> rates,
        DateOnly date)
    {
        var result = new Dictionary<string, double>(StringComparer.Ordinal);
        foreach (var rate in rates.Where(item => item.Date == date))
        {
            result[rate.Currency] = rate.Value;
        }
        return result;
    }

    private static string FormatDate(DateOnly date)
    {
        return date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    }

    private static double RoundResult(double value)
    {
        if (!double.IsFinite(value))
        {
            throw new InvalidOperationException("Результат обчислення не є скінченним числом.");
        }

        // Округлюємо лише кінцеве значення, до чотирьох знаків після коми.
        return Math.Round(value, 4, MidpointRounding.AwayFromZero);
    }
}
